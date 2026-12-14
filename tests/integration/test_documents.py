"""Integration tests for document bundles and portal links (task 022a).

All document facts are synthetic; no message is sent and no real portal exists.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from quote_fixtures import make_quote_for, make_user
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from travelos.booking.models import Booking
from travelos.core.db import DEFAULT_TENANT_ID
from travelos.core.models import HumanTask
from travelos.documents.models import PortalLink
from travelos.documents.service import DocumentMismatchError, DocumentService, PortalLinkError
from travelos.security.totp import generate_code

NOW = datetime(2026, 12, 15, 9, 0, tzinfo=UTC)


def seed_booking(db: Session) -> Booking:
    quote = make_quote_for(db, None)
    row = Booking(
        tenant_id=DEFAULT_TENANT_ID,
        quote_id=quote.id,
        revision_number=1,
        supplier="MockAir",
        offer_id="offer-docs",
        traveller_count=2,
        total_paise=108_400,
        currency="INR",
        state="CONFIRMED",
    )
    db.add(row)
    db.flush()
    return row


def consistent_docs() -> tuple[tuple[str, str, dict[str, object]], ...]:
    return (
        (
            "itinerary",
            "ITIN-1",
            {
                "traveller_names": ["Asha Test"],
                "pnr": "ABC123",
                "start_date": "2027-02-10",
                "end_date": "2027-02-13",
                "amount_paise": 108_400,
                "currency": "INR",
            },
        ),
        (
            "ticket",
            "TICKET-1",
            {
                "traveller_names": ["Asha Test"],
                "pnr": "ABC123",
                "start_date": "2027-02-10",
                "end_date": "2027-02-13",
                "amount_paise": 108_400,
                "currency": "INR",
            },
        ),
    )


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


def test_consistency_link_issue_expiry_and_revocation(db: Session) -> None:
    booking = seed_booking(db)
    user = make_user(db)
    target = DocumentService(db)
    bundle = target.create_bundle(
        booking_id=booking.id, documents=consistent_docs(), created_by=user.id
    )

    report = target.check(bundle.id, now=NOW)
    assert report.passed
    issued = target.issue_link(bundle.id, created_by=user.id, ttl_minutes=60, now=NOW)
    assert issued.expires_at == NOW + timedelta(hours=1)

    stored = db.execute(select(PortalLink).where(PortalLink.id == issued.link_id)).scalars().one()
    assert stored.token_hash != issued.token
    assert len(stored.token_hash) == 64

    view = target.read_portal(issued.token, now=NOW + timedelta(minutes=1))
    assert view.bundle_id == bundle.id
    assert len(view.documents) == 2
    assert stored.last_used_at is not None

    target.revoke_link(issued.link_id, actor_id=user.id, now=NOW)
    with pytest.raises(PortalLinkError):
        target.read_portal(issued.token, now=NOW + timedelta(minutes=2))

    expired = target.issue_link(bundle.id, created_by=user.id, ttl_minutes=30, now=NOW)
    with pytest.raises(PortalLinkError):
        target.read_portal(expired.token, now=NOW + timedelta(minutes=31))


def test_mismatched_documents_are_blocked(db: Session) -> None:
    booking = seed_booking(db)
    user = make_user(db)
    target = DocumentService(db)
    documents = consistent_docs()
    documents[1][2]["pnr"] = "DIFFERENT"
    bundle = target.create_bundle(booking_id=booking.id, documents=documents, created_by=user.id)

    report = target.check(bundle.id, now=NOW)
    assert not report.passed
    assert "mismatch:pnr" in report.codes
    with pytest.raises(DocumentMismatchError):
        target.issue_link(bundle.id, created_by=user.id, now=NOW)

    tasks = list(
        db.execute(select(HumanTask).where(HumanTask.task_type == "documents.mismatch")).scalars()
    )
    assert len(tasks) == 1


def test_portal_api_requires_crm_write_and_token(
    auth_client: TestClient,
    make_user,
    login,
    db_factory: sessionmaker[Session],
) -> None:
    with db_factory() as db:
        booking = seed_booking(db)
        booking_id = booking.id
        db.commit()

    token = login_as(login, auth_client, make_user, "agent")
    headers = {"Authorization": f"Bearer {token}"}
    payload = {
        "booking_id": str(booking_id),
        "documents": [
            {
                "kind": kind,
                "reference": reference,
                "data": data,
            }
            for kind, reference, data in consistent_docs()
        ],
    }
    created = auth_client.post("/documents/bundles", json=payload, headers=headers)
    assert created.status_code == 200, created.text
    bundle_id = created.json()["id"]

    checked = auth_client.post(f"/documents/bundles/{bundle_id}/check", headers=headers)
    assert checked.status_code == 200, checked.text
    assert checked.json()["passed"] is True

    linked = auth_client.post(
        f"/documents/bundles/{bundle_id}/links",
        json={"ttl_minutes": 60},
        headers=headers,
    )
    assert linked.status_code == 200, linked.text
    portal_token = linked.json()["token"]

    viewed = auth_client.get(f"/public/documents/{portal_token}")
    assert viewed.status_code == 200, viewed.text
    assert viewed.json()["bundle_id"] == bundle_id

    revoked = auth_client.post(
        f"/documents/links/{linked.json()['link_id']}/revoke", headers=headers
    )
    assert revoked.status_code == 200, revoked.text
    assert auth_client.get(f"/public/documents/{portal_token}").status_code == 404

    accountant = login_as(login, auth_client, make_user, "accountant")
    denied = auth_client.post(
        "/documents/bundles", json=payload, headers={"Authorization": f"Bearer {accountant}"}
    )
    assert denied.status_code == 403


def test_render_uses_fixture_sections_and_never_invents_visa_rules(db: Session) -> None:
    booking = seed_booking(db)
    user = make_user(db)
    target = DocumentService(db)
    bundle = target.create_bundle(
        booking_id=booking.id, documents=consistent_docs(), created_by=user.id
    )
    target.check(bundle.id, now=NOW)

    captured: list[str] = []
    pdf = target.render_bundle(
        bundle.id,
        renderer=lambda html: captured.append(html) or b"%PDF-1.4 fixture",
    )
    assert pdf.startswith(b"%PDF")
    html = captured[0]
    assert "To be confirmed" in html
    assert "Not available" in html
    assert "visa rule" not in html.lower()

    target.render_bundle(
        bundle.id,
        renderer=lambda value: captured.append(value) or b"%PDF",
        weather="Synthetic sunny",
        fx="Synthetic 1 INR = 1 INR",
        visa_source_verified=True,
        visa_text="Staff-verified synthetic note",
    )
    assert "Synthetic sunny" in captured[1]
    assert "Staff-verified synthetic note" in captured[1]
    assert "To be confirmed" not in captured[1]


def test_delivery_is_an_approval_request_and_never_sends(db: Session) -> None:
    booking = seed_booking(db)
    user = make_user(db)
    target = DocumentService(db)
    bundle = target.create_bundle(
        booking_id=booking.id, documents=consistent_docs(), created_by=user.id
    )
    target.check(bundle.id, now=NOW)

    delivery = target.request_delivery(bundle.id, channel="email", requested_by=user.id)
    assert delivery.status == "pending_approval"
    assert delivery.channel == "email"
    assert delivery.requested_by == user.id

    mismatched = target.create_bundle(
        booking_id=booking.id, documents=consistent_docs(), created_by=user.id
    )
    with pytest.raises(DocumentMismatchError):
        target.request_delivery(mismatched.id, channel="email", requested_by=user.id)
