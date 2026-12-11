"""Integration tests for the booking API (task 020b). No real supplier calls."""

from __future__ import annotations

from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from quote_fixtures import make_quote_for
from sqlalchemy.orm import Session, sessionmaker

from travelos.security.totp import generate_code

MFA_ROLES = {"owner", "admin"}


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def login_as(login, client: TestClient, make_user, role: str) -> str:
    user = make_user(
        email=f"{role}-{uuid4().hex[:8]}@example.test",
        role=role,
        mfa_enrolled=role in MFA_ROLES,
    )
    code = generate_code(user.mfa_secret) if user.mfa_secret else None
    response = login(client, user, code=code)
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def seed_quote(db_factory: sessionmaker[Session]) -> UUID:
    with db_factory() as db:
        quote = make_quote_for(db, None)
        db.commit()
        return quote.id


def test_booking_api_drives_confirmation_revalidation_and_ticketing(
    auth_client: TestClient,
    make_user,
    login,
    db_factory: sessionmaker[Session],
) -> None:
    quote_id = seed_quote(db_factory)
    token = login_as(login, auth_client, make_user, "agent")

    created = auth_client.post(
        "/bookings",
        json={
            "quote_id": str(quote_id),
            "supplier": "MockAir",
            "offer_id": "offer-synthetic",
            "traveller_count": 2,
        },
        headers=bearer(token),
    )
    assert created.status_code == 200, created.text
    booking_id = created.json()["id"]
    assert created.json()["state"] == "PENDING_CONFIRMATION"

    missing_tolerance = auth_client.post(
        f"/bookings/{booking_id}/revalidate",
        json={"current_total_paise": created.json()["total_paise"]},
        headers=bearer(token),
    )
    assert missing_tolerance.status_code == 409
    assert missing_tolerance.json()["error"] == "booking_needs_config"

    confirmed = auth_client.post(f"/bookings/{booking_id}/confirm", headers=bearer(token))
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["state"] == "REVALIDATING"
    assert confirmed.json()["confirmed_by"]

    revalidated = auth_client.post(
        f"/bookings/{booking_id}/revalidate",
        json={"current_total_paise": created.json()["total_paise"], "tolerance_paise": 0},
        headers=bearer(token),
    )
    assert revalidated.status_code == 200, revalidated.text
    assert revalidated.json()["state"] == "HELD"

    held = auth_client.post(
        f"/bookings/{booking_id}/hold",
        json={"idempotency_key": "hold-api-key"},
        headers=bearer(token),
    )
    assert held.status_code == 200, held.text
    assert "hold-" in held.json()["result"]["hold_id"]

    ticketed = auth_client.post(
        f"/bookings/{booking_id}/ticket",
        json={"idempotency_key": "ticket-api-key"},
        headers=bearer(token),
    )
    assert ticketed.status_code == 200, ticketed.text
    assert "booking-" in ticketed.json()["result"]["booking_ref"]

    documents = auth_client.post(
        f"/bookings/{booking_id}/documents",
        json={"ticket_ref": "TICKET-API-1", "voucher_ref": "VOUCHER-API-1"},
        headers=bearer(token),
    )
    assert documents.status_code == 200, documents.text
    assert documents.json()["ticket_ref"] == "TICKET-API-1"

    payment = auth_client.post(
        f"/bookings/{booking_id}/supplier-payments",
        json={
            "amount_paise": 100_000,
            "currency": documents.json()["currency"],
            "reference": "manual-api-reference",
        },
        headers=bearer(token),
    )
    assert payment.status_code == 200, payment.text
    assert payment.json()["recorded_by"]


def test_booking_mutations_require_crm_write(
    auth_client: TestClient,
    make_user,
    login,
    db_factory: sessionmaker[Session],
) -> None:
    quote_id = seed_quote(db_factory)
    accountant = login_as(login, auth_client, make_user, "accountant")
    denied = auth_client.post(
        "/bookings",
        json={
            "quote_id": str(quote_id),
            "supplier": "MockAir",
            "offer_id": "offer-synthetic",
            "traveller_count": 1,
        },
        headers=bearer(accountant),
    )
    assert denied.status_code == 403
