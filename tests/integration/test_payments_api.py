"""Integration tests for payment API routes and daily jobs (task 019b).

All identities, amounts and gateway events are synthetic. No gateway is called
and no money moves.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from datetime import timedelta
from types import SimpleNamespace
from uuid import UUID, uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
from quote_fixtures import NOW, make_quote_for
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from travelos.api.app import create_app
from travelos.core.config import Settings
from travelos.core.models import HumanTask, User
from travelos.payments.service import PaymentService, ScheduleItem
from travelos.quotes.store import QuoteStore
from travelos.security.totp import generate_code

SECRET = "synthetic-payment-webhook-secret"


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def make_client(database_url: str, test_settings: Settings) -> TestClient:
    settings = test_settings.model_copy(update={"payment_webhook_secret": SecretStr(SECRET)})
    app: FastAPI = create_app(settings.model_copy(update={"database_url": database_url}))
    return TestClient(app)


def close_client(client: TestClient) -> None:
    client.close()
    client.app.state.engine.dispose()


def login_as(login, client: TestClient, make_user_fixture, role: str) -> str:
    user = make_user_fixture(
        email=f"{role}-{uuid4().hex[:8]}@example.test",
        role=role,
        mfa_enrolled=role in {"owner", "admin"},
    )
    code = generate_code(user.mfa_secret) if user.mfa_secret else None
    response = login(client, user, code=code)
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def seed_paid_link(db_factory: sessionmaker[Session]) -> tuple[UUID, UUID, str]:
    with db_factory() as db:
        quote = make_quote_for(db, None)
        user = User(
            email=f"payer-{uuid4().hex[:8]}@example.test",
            password_hash="x" * 20,
            role="owner",
        )
        db.add(user)
        db.flush()
        total = QuoteStore(db).load(quote.id).current.total.paise
        target = PaymentService(db)
        plan = target.create_schedule(
            quote_id=quote.id,
            items=(ScheduleItem("Full amount", total),),
            requested_by=user.id,
        )
        target._approvals = SimpleNamespace(
            submit=lambda *_args, **_kwargs: SimpleNamespace(
                decision=SimpleNamespace(decision=SimpleNamespace(value="auto")),
                approval=None,
            )
        )
        link = target.request_link(schedule_id=plan.id, requested_by=user.id, now=NOW)
        raw = json.dumps(
            {
                "event_id": f"evt-{uuid4().hex[:8]}",
                "gateway_ref": link.gateway_ref,
                "status": "paid",
                "occurred_at": (NOW + timedelta(minutes=5)).isoformat(),
            }
        ).encode()
        signature = "sha256=" + hmac.new(SECRET.encode(), raw, hashlib.sha256).hexdigest()
        target.record_webhook(raw=raw, signature=signature, secret=SECRET, now=NOW)
        db.commit()
        return plan.id, link.id, link.gateway_ref


def test_schedules_and_links_require_billing_permissions(
    database_url: str,
    test_settings: Settings,
    login,
    make_user,
    db_factory: sessionmaker[Session],
) -> None:
    with db_factory() as db:
        quote = make_quote_for(db, None)
        total = QuoteStore(db).load(quote.id).current.total.paise
        quote_id = quote.id
        db.commit()

    client = make_client(database_url, test_settings)
    accountant = login_as(login, client, make_user, "accountant")
    payload = {
        "quote_id": str(quote_id),
        "items": [
            {"label": "Deposit", "amount_paise": total // 2},
            {"label": "Balance", "amount_paise": total - total // 2},
        ],
    }

    created = client.post("/payments/schedules", json=payload, headers=bearer(accountant))
    assert created.status_code == 200, created.text
    assert created.json()["total_paise"] == total
    schedule_id = created.json()["id"]

    link = client.post(
        "/payments/links", json={"schedule_id": schedule_id}, headers=bearer(accountant)
    )
    assert link.status_code == 200, link.text
    assert link.json()["status"] == "pending_approval"
    assert link.json()["url"] is None

    read = client.get(f"/payments/links/{link.json()['id']}", headers=bearer(accountant))
    assert read.status_code == 200
    agent = login_as(login, client, make_user, "agent")
    denied = client.get(f"/payments/links/{link.json()['id']}", headers=bearer(agent))
    assert denied.status_code == 403
    client.close()
    client.app.state.engine.dispose()


def test_webhook_is_hmac_authenticated_and_public(
    database_url: str,
    test_settings: Settings,
    db_factory: sessionmaker[Session],
) -> None:
    _, _, reference = seed_paid_link(db_factory)
    client = make_client(database_url, test_settings)
    raw = json.dumps(
        {
            "event_id": f"evt-{uuid4().hex[:8]}",
            "gateway_ref": reference,
            "status": "refunded",
            "occurred_at": (NOW + timedelta(minutes=10)).isoformat(),
        }
    ).encode()
    signature = "sha256=" + hmac.new(SECRET.encode(), raw, hashlib.sha256).hexdigest()

    bad = client.post(
        "/payments/webhook",
        content=raw,
        headers={"X-Payment-Signature": "sha256=" + "0" * 64},
    )
    assert bad.status_code == 422

    good = client.post("/payments/webhook", content=raw, headers={"X-Payment-Signature": signature})
    assert good.status_code == 200, good.text
    assert good.json()["decision"] == "applied"
    assert good.json()["status"] == "refunded"
    client.close()
    client.app.state.engine.dispose()


def test_refund_is_recorded_then_marked_executed_by_a_human(
    database_url: str,
    test_settings: Settings,
    login,
    make_user,
    db_factory: sessionmaker[Session],
) -> None:
    _, link_id, _ = seed_paid_link(db_factory)
    client = make_client(database_url, test_settings)
    accountant = login_as(login, client, make_user, "accountant")
    payload = {"link_id": str(link_id), "amount_paise": 100, "reason_code": "customer_request"}

    created = client.post("/payments/refunds", json=payload, headers=bearer(accountant))
    assert created.status_code == 200, created.text
    refund_id = created.json()["id"]
    assert created.json()["status"] == "requested"

    duplicate = client.post("/payments/refunds", json=payload, headers=bearer(accountant))
    assert duplicate.status_code == 422
    assert duplicate.json()["error"] == "invalid_payment_request"

    done = client.post(f"/payments/refunds/{refund_id}/executed", headers=bearer(accountant))
    assert done.status_code == 200, done.text
    assert done.json()["status"] == "executed"
    assert done.json()["executed_by"]

    listed = client.get("/payments/refunds", headers=bearer(accountant))
    assert [row["id"] for row in listed.json()] == [refund_id]
    client.close()
    client.app.state.engine.dispose()


def test_reconciliation_and_reminders_create_idempotent_human_tasks(db: Session) -> None:
    quote = make_quote_for(db, None)
    user = User(
        email=f"jobs-{uuid4().hex[:8]}@example.test",
        password_hash="x" * 20,
        role="owner",
    )
    db.add(user)
    db.flush()
    total = QuoteStore(db).load(quote.id).current.total.paise
    target = PaymentService(db)
    plan = target.create_schedule(
        quote_id=quote.id,
        items=(ScheduleItem("Full amount", total),),
        requested_by=user.id,
    )
    target._approvals = SimpleNamespace(
        submit=lambda *_args, **_kwargs: SimpleNamespace(
            decision=SimpleNamespace(decision=SimpleNamespace(value="auto")),
            approval=None,
        )
    )
    link = target.request_link(schedule_id=plan.id, requested_by=user.id, now=NOW)
    link.created_at = NOW - timedelta(hours=48)
    db.flush()

    first = target.reconcile(now=NOW)
    assert first.stale_links == 1
    assert len(first.task_ids) == 1
    second = target.reconcile(now=NOW)
    assert second.task_ids == ()
    tasks = list(
        db.execute(
            select(HumanTask).where(HumanTask.task_type == "payment.reconciliation")
        ).scalars()
    )
    assert len(tasks) == 1
    assert "card" not in tasks[0].title.lower()

    plan.status = "active"
    plan.items = [
        {"label": "Deposit", "amount_paise": total, "due_at": (NOW - timedelta(days=1)).isoformat()}
    ]
    db.flush()
    assert target.reminders(now=NOW) == 1
    assert target.reminders(now=NOW) == 0
