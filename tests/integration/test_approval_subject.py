"""Integration tests for the approval subject read model (task 017c1).

The review screen needs the thing behind an approval, not just the approval row.
These tests seed a real quote (revision, lines, stored calculation, itinerary,
requirement and inbound messages) and drive ``GET /approvals/{id}/subject``:

* an agent sees the quote, its exact price breakdown, the itinerary with the
  supplier's uninterpreted fare rules, the extracted requirement and the
  original inbound messages;
* a second revision exposes the recorded diff;
* an accountant keeps the price but not the customer conversation;
* a non-quote subject is reported as unsupported instead of invented;
* a deleted quote, an unknown revision and another tenant fail closed.

Every customer, message, offer, price and identity here is synthetic.
"""

from __future__ import annotations

from datetime import timedelta
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from quote_fixtures import NOW, make_inquiry, make_quote_for, record_price
from sqlalchemy.orm import Session, sessionmaker

from travelos.approval.models import ApprovalRequest
from travelos.channels.models import Conversation, Message
from travelos.core.db import DEFAULT_TENANT_ID
from travelos.inquiry.models import Inquiry, RequirementRow
from travelos.quotes.store import QuoteStore
from travelos.security.totp import generate_code

MFA_ROLES = {"owner", "admin"}


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def login_as(login, client: TestClient, make_user, role: str) -> tuple[str, UUID]:
    user = make_user(
        email=f"{role}-{uuid4().hex[:8]}@example.test",
        role=role,
        mfa_enrolled=role in MFA_ROLES,
    )
    code = generate_code(user.mfa_secret) if user.mfa_secret else None
    response = login(client, user, code=code)
    assert response.status_code == 200, response.text
    return response.json()["access_token"], user.id


def seed(
    db_factory: sessionmaker[Session],
    *,
    tenant_id: UUID = DEFAULT_TENANT_ID,
    with_conversation: bool = True,
    message_count: int = 1,
    subject_type: str = "quote",
    subject_id: UUID | None = None,
    proposed: dict[str, object] | None = None,
    second_revision: bool = False,
) -> dict[str, UUID | int]:
    """Build one quote, its context and a pending approval for it."""

    with db_factory() as db:
        inquiry_id = make_inquiry(db)
        if with_conversation:
            conversation = Conversation(
                tenant_id=tenant_id,
                channel="whatsapp",
                external_thread_id=uuid4().hex,
            )
            db.add(conversation)
            db.flush()
            inquiry = db.get(Inquiry, inquiry_id)
            assert inquiry is not None
            inquiry.conversation_id = conversation.id
            db.add(
                RequirementRow(
                    tenant_id=tenant_id,
                    inquiry_id=inquiry_id,
                    version=2,
                    data={"destinations": ["Goa"], "adults": 2},
                    field_confidence={"destinations": 0.91},
                    source_spans={"destinations": [{"start": 5, "end": 8}]},
                    missing_fields=[{"field": "start_date"}],
                    prompt_name="inquiry.parse",
                    prompt_version=4,
                    provider="mock",
                    model="mock-small",
                )
            )
            for index in range(message_count):
                db.add(
                    Message(
                        tenant_id=tenant_id,
                        conversation_id=conversation.id,
                        direction="inbound",
                        channel="whatsapp",
                        body=f"Goa trip {index}",
                        external_id=uuid4().hex,
                        occurred_at=NOW + timedelta(minutes=index),
                    )
                )

        quote = make_quote_for(db, inquiry_id)
        if second_revision:
            calculation, _ = record_price(db, net_paise=140_000, now=NOW)
            itinerary_id = QuoteStore(db).load(quote.id).current.itinerary_id
            quote = QuoteStore(db).add_revision(
                quote.id,
                calculation_id=calculation.id,
                itinerary_id=itinerary_id,
            )

        total = QuoteStore(db).load(quote.id).current.total
        quote.state = "PENDING_APPROVAL"
        approval = ApprovalRequest(
            tenant_id=tenant_id,
            action_type="quote.send",
            subject_type=subject_type,
            subject_id=quote.id if subject_id is None else subject_id,
            status="pending",
            level="A1",
            proposed=proposed
            if proposed is not None
            else {
                "revision_number": quote.current_revision,
                "total_paise": total.paise,
                "currency": total.currency,
                "channel": "email",
                "purpose": "transactional",
            },
            requires_four_eyes=False,
            approvals_needed=1,
            approvals_count=0,
        )
        db.add(approval)
        db.commit()
        return {
            "approval": approval.id,
            "quote": quote.id,
            "total": total.paise,
        }


def subject(client: TestClient, token: str, approval_id: UUID) -> dict[str, object]:
    response = client.get(f"/approvals/{approval_id}/subject", headers=bearer(token))
    assert response.status_code == 200, response.text
    return response.json()


def test_agent_sees_the_quote_behind_the_approval(
    auth_client: TestClient,
    make_user,
    login,
    db_factory: sessionmaker[Session],
) -> None:
    seeded = seed(db_factory)
    token, _ = login_as(login, auth_client, make_user, "agent")

    body = subject(auth_client, token, seeded["approval"])

    assert body["kind"] == "quote"
    assert body["unsupported_reason"] is None
    assert body["context_visible"] is True
    assert body["subject_type"] == "quote"
    assert body["subject_id"] == str(seeded["quote"])

    quote = body["quote"]
    assert quote["quote_id"] == str(seeded["quote"])
    assert quote["state"] == "PENDING_APPROVAL"
    assert quote["channel"] == "email"
    assert quote["purpose"] == "transactional"
    assert quote["requested_revision"] == 1
    assert quote["revision"]["number"] == 1
    assert quote["requested_total"]["paise"] == seeded["total"]
    assert quote["requested_total_matches"] is True
    assert quote["diff"] is None

    lines = quote["revision"]["lines"]
    assert lines
    assert lines[0]["amount"]["paise"] > 0
    assert {line["kind"] for line in lines} <= {
        "supplier",
        "margin",
        "tax",
        "gateway",
        "rounding",
    }

    pricing = quote["pricing"]
    assert pricing["status"] in {"ok", "uncompetitive"}
    assert pricing["floor"]["paise"] <= pricing["target"]["paise"]
    assert pricing["target"]["paise"] <= pricing["ceiling"]["paise"]
    assert pricing["customer_price"]["paise"] == seeded["total"]
    assert pricing["rule_version"] >= 1
    assert pricing["lines"]

    requirement = body["requirement"]
    assert requirement["version"] == 2
    assert requirement["data"]["destinations"] == ["Goa"]
    assert requirement["field_confidence"]["destinations"] == 0.91
    assert requirement["source_spans"]["destinations"] == [{"start": 5, "end": 8}]
    assert requirement["missing_fields"] == [{"field": "start_date"}]
    assert requirement["prompt_name"] == "inquiry.parse"

    assert [message["body"] for message in body["messages"]] == ["Goa trip 0"]

    itinerary = quote["itinerary"]
    assert itinerary["trip_kind"]
    assert {item["component_type"] for item in itinerary["items"]} == {
        "flight",
        "hotel",
        "transfer",
    }
    flight = next(item for item in itinerary["items"] if item["component_type"] == "flight")
    assert flight["fare_rules"]["cancellation"]["refundable"] is True
    assert flight["supplier"] == "MockAir"


def test_second_revision_shows_the_recorded_diff(
    auth_client: TestClient,
    make_user,
    login,
    db_factory: sessionmaker[Session],
) -> None:
    seeded = seed(db_factory, second_revision=True)
    token, _ = login_as(login, auth_client, make_user, "agent")

    body = subject(auth_client, token, seeded["approval"])

    quote = body["quote"]
    assert quote["revision"]["number"] == 2
    diff = quote["diff"]
    assert diff["previous_number"] == 1
    assert diff["current_number"] == 2
    assert diff["total_after"]["paise"] == seeded["total"]
    assert diff["total_delta"]["paise"] == (
        diff["total_after"]["paise"] - diff["total_before"]["paise"]
    )
    assert diff["itinerary_changed"] is False
    assert any(line["change"] == "changed" for line in diff["lines"])


def test_accountant_keeps_the_price_but_not_the_conversation(
    auth_client: TestClient,
    make_user,
    login,
    db_factory: sessionmaker[Session],
) -> None:
    seeded = seed(db_factory)
    token, _ = login_as(login, auth_client, make_user, "accountant")

    body = subject(auth_client, token, seeded["approval"])

    assert body["context_visible"] is False
    assert body["messages"] is None
    assert body["requirement"] is None
    assert body["quote"]["pricing"]["customer_price"]["paise"] == seeded["total"]


def test_messages_are_the_ten_most_recent_in_order(
    auth_client: TestClient,
    make_user,
    login,
    db_factory: sessionmaker[Session],
) -> None:
    seeded = seed(db_factory, message_count=12)
    token, _ = login_as(login, auth_client, make_user, "agent")

    body = subject(auth_client, token, seeded["approval"])

    bodies = [message["body"] for message in body["messages"]]
    assert bodies == [f"Goa trip {index}" for index in range(2, 12)]


def test_a_non_quote_subject_is_reported_as_unsupported(
    auth_client: TestClient,
    make_user,
    login,
    db_factory: sessionmaker[Session],
) -> None:
    seeded = seed(
        db_factory,
        subject_type="message",
        subject_id=uuid4(),
        proposed={},
    )
    token, _ = login_as(login, auth_client, make_user, "agent")

    body = subject(auth_client, token, seeded["approval"])

    assert body["kind"] == "unsupported"
    assert body["quote"] is None
    assert body["unsupported_reason"]


def test_a_deleted_quote_is_a_conflict_not_an_empty_view(
    auth_client: TestClient,
    make_user,
    login,
    db_factory: sessionmaker[Session],
) -> None:
    seeded = seed(db_factory, subject_id=uuid4())
    token, _ = login_as(login, auth_client, make_user, "agent")

    response = auth_client.get(f"/approvals/{seeded['approval']}/subject", headers=bearer(token))

    assert response.status_code == 409
    assert response.json()["error"] == "subject_unavailable"


def test_a_revision_that_does_not_exist_is_a_conflict(
    auth_client: TestClient,
    make_user,
    login,
    db_factory: sessionmaker[Session],
) -> None:
    seeded = seed(
        db_factory,
        proposed={"revision_number": 99, "total_paise": 1, "currency": "INR"},
    )
    token, _ = login_as(login, auth_client, make_user, "agent")

    response = auth_client.get(f"/approvals/{seeded['approval']}/subject", headers=bearer(token))

    assert response.status_code == 409
    assert response.json()["error"] == "subject_unavailable"


def test_another_tenants_approval_is_not_found(
    auth_client: TestClient,
    make_user,
    login,
    db_factory: sessionmaker[Session],
) -> None:
    seeded = seed(db_factory, tenant_id=uuid4())
    token, _ = login_as(login, auth_client, make_user, "agent")

    response = auth_client.get(f"/approvals/{seeded['approval']}/subject", headers=bearer(token))

    assert response.status_code == 404
    assert response.json()["error"] == "approval_not_found"
