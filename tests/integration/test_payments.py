"""Integration tests for mock payment schedules, approval-gated links and webhooks.

No gateway is contacted and no money moves. All identifiers, amounts and URLs
are synthetic engineering fixtures.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from quote_fixtures import NOW, make_quote_for, make_user
from sqlalchemy import select
from sqlalchemy.orm import Session

from travelos.approval.errors import PolicyDeniedError
from travelos.core.models import AuditLog
from travelos.payments.models import EventDecision, LinkStatus, PaymentEvent
from travelos.payments.service import (
    PaymentNotFoundError,
    PaymentPolicyError,
    PaymentService,
    PaymentValidationError,
    ScheduleItem,
)
from travelos.quotes.store import QuoteStore

SECRET = "synthetic-webhook-secret"


def service(db: Session) -> PaymentService:
    return PaymentService(db)


def signed(payload: dict[str, object]) -> tuple[bytes, str]:
    raw = json.dumps(payload).encode()
    return raw, "sha256=" + hmac.new(SECRET.encode(), raw, hashlib.sha256).hexdigest()


def auto_approve(target: PaymentService) -> None:
    target._approvals = SimpleNamespace(
        submit=lambda *_args, **_kwargs: SimpleNamespace(
            decision=SimpleNamespace(decision=SimpleNamespace(value="auto")),
            approval=None,
        )
    )


def webhook(event_id: str, gateway_ref: str, status: str, occurred: datetime) -> tuple[bytes, str]:
    return signed(
        {
            "event_id": event_id,
            "gateway_ref": gateway_ref,
            "status": status,
            "occurred_at": occurred.isoformat(),
        }
    )


def test_schedule_requires_exact_paise_total_and_is_audited(db: Session) -> None:
    quote = make_quote_for(db, None)
    requestor = make_user(db)
    total = QuoteStore(db).load(quote.id).current.total.paise
    items = (ScheduleItem("Deposit", total // 2), ScheduleItem("Balance", total - total // 2))

    plan = service(db).create_schedule(quote_id=quote.id, items=items, requested_by=requestor.id)
    db.flush()

    assert plan.total_paise == total
    assert len(plan.items) == 2
    rows = list(
        db.execute(select(AuditLog).where(AuditLog.action == "payment.schedule.created")).scalars()
    )
    assert len(rows) == 1
    assert rows[0].after is not None
    assert rows[0].after["total_paise"] == total

    with pytest.raises(PaymentValidationError):
        service(db).create_schedule(
            quote_id=quote.id,
            items=(ScheduleItem("Wrong", total + 1),),
            requested_by=requestor.id,
        )


def test_link_creation_is_approval_gated_and_never_sends(db: Session) -> None:
    quote = make_quote_for(db, None)
    requestor = make_user(db)
    total = QuoteStore(db).load(quote.id).current.total.paise
    target = service(db)
    plan = target.create_schedule(
        quote_id=quote.id,
        items=(ScheduleItem("Full amount", total),),
        requested_by=requestor.id,
    )

    link = target.request_link(schedule_id=plan.id, requested_by=requestor.id, now=NOW)

    assert link.status == LinkStatus.PENDING_APPROVAL.value
    assert link.approval_id is not None
    assert link.url is None
    assert link.gateway_ref.startswith("pending-")


def test_auto_approved_link_uses_only_the_mock_url(db: Session) -> None:
    quote = make_quote_for(db, None)
    requestor = make_user(db)
    total = QuoteStore(db).load(quote.id).current.total.paise
    target = service(db)
    plan = target.create_schedule(
        quote_id=quote.id,
        items=(ScheduleItem("Full amount", total),),
        requested_by=requestor.id,
    )
    auto_approve(target)

    link = target.request_link(schedule_id=plan.id, requested_by=requestor.id, now=NOW)

    assert link.status == LinkStatus.CREATED.value
    assert link.url is not None and link.url.startswith("https://payments.invalid/mock/")
    assert "mock-" in link.gateway_ref


def test_duplicate_late_and_out_of_order_webhooks_are_handled(db: Session) -> None:
    quote = make_quote_for(db, None)
    requestor = make_user(db)
    total = QuoteStore(db).load(quote.id).current.total.paise
    target = service(db)
    plan = target.create_schedule(
        quote_id=quote.id,
        items=(ScheduleItem("Full amount", total),),
        requested_by=requestor.id,
    )
    auto_approve(target)
    link = target.request_link(schedule_id=plan.id, requested_by=requestor.id, now=NOW)

    raw, signature = webhook("evt-1", link.gateway_ref, "paid", NOW + timedelta(minutes=5))
    first = target.record_webhook(raw=raw, signature=signature, secret=SECRET, now=NOW)
    assert first.decision is EventDecision.APPLIED
    assert link.status == "paid"

    duplicate = target.record_webhook(raw=raw, signature=signature, secret=SECRET, now=NOW)
    assert duplicate.decision is EventDecision.DUPLICATE
    assert link.status == "paid"
    assert len(list(db.query(PaymentEvent).filter_by(link_id=link.id))) == 1

    late_raw, late_sig = webhook("evt-2", link.gateway_ref, "refunded", NOW)
    late = target.record_webhook(raw=late_raw, signature=late_sig, secret=SECRET, now=NOW)
    assert late.decision is EventDecision.LATE
    assert link.status == "paid"

    newer_raw, newer_sig = webhook(
        "evt-3", link.gateway_ref, "refunded", NOW + timedelta(minutes=10)
    )
    newer = target.record_webhook(raw=newer_raw, signature=newer_sig, secret=SECRET, now=NOW)
    assert newer.decision is EventDecision.APPLIED
    assert link.status == "refunded"


def test_webhook_signature_and_gateway_ref_are_checked(db: Session) -> None:
    with pytest.raises(ValueError):
        service(db).record_webhook(
            raw=b'{"event_id":"x"}',
            signature="sha256=" + "0" * 64,
            secret=SECRET,
        )
    raw, signature = webhook("evt-x", "mock-unknown", "paid", NOW)
    with pytest.raises(PaymentNotFoundError):
        service(db).record_webhook(raw=raw, signature=signature, secret=SECRET)


def test_denied_policy_refuses_a_link(db: Session) -> None:
    quote = make_quote_for(db, None)
    requestor = make_user(db)
    total = QuoteStore(db).load(quote.id).current.total.paise
    target = service(db)
    plan = target.create_schedule(
        quote_id=quote.id,
        items=(ScheduleItem("Full amount", total),),
        requested_by=requestor.id,
    )

    def deny(*_args: object, **_kwargs: object) -> object:
        raise PolicyDeniedError("payment.create_link")

    target._approvals = SimpleNamespace(submit=deny)
    with pytest.raises(PaymentPolicyError):
        target.request_link(schedule_id=plan.id, requested_by=requestor.id, now=NOW)
