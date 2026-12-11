"""Integration tests for the invoice API (task 021b). No real invoice is filed."""

from __future__ import annotations

from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from quote_fixtures import make_quote_for
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from travelos.billing.models import InvoiceSeries
from travelos.booking.models import Booking
from travelos.core.db import DEFAULT_TENANT_ID
from travelos.pricing.store import PricingStore
from travelos.quotes.store import QuoteStore
from travelos.security.totp import generate_code

SERIES = "API-INV"
FY = "2026-27"


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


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


def seed(db_factory: sessionmaker[Session]) -> tuple[UUID, int]:
    with db_factory() as db:
        existing = (
            db.execute(
                select(InvoiceSeries).where(
                    InvoiceSeries.tenant_id == DEFAULT_TENANT_ID,
                    InvoiceSeries.series == SERIES,
                    InvoiceSeries.financial_year == FY,
                )
            )
            .scalars()
            .first()
        )
        if existing is None:
            db.add(
                InvoiceSeries(
                    tenant_id=DEFAULT_TENANT_ID, series=SERIES, financial_year=FY, last_number=0
                )
            )
        quote = make_quote_for(db, None)
        db.flush()
        booking = Booking(
            tenant_id=DEFAULT_TENANT_ID,
            quote_id=quote.id,
            revision_number=1,
            supplier="MockAir",
            offer_id="offer-api",
            traveller_count=2,
            total_paise=100_000,
            currency="INR",
            state="CONFIRMED",
        )
        db.add(booking)
        db.flush()
        calculation = PricingStore(db).get_calculation(
            QuoteStore(db).load(quote.id).current.price_calculation_id
        )
        assert calculation is not None
        price = calculation.outputs["customer_price"]["paise"]
        db.commit()
        return booking.id, price


def test_invoice_api_requires_accountant_approval_to_issue(
    auth_client: TestClient,
    make_user,
    login,
    db_factory: sessionmaker[Session],
) -> None:
    booking_id, price = seed(db_factory)
    accountant = login_as(login, auth_client, make_user, "accountant")
    payload = {
        "booking_id": str(booking_id),
        "kind": "proforma",
        "series": SERIES,
        "financial_year": FY,
        "lines": [
            {
                "kind": "customer_receipt",
                "amount_paise": price,
                "currency": "INR",
                "source_type": "payment_link",
            }
        ],
    }

    created = auth_client.post("/billing/invoices", json=payload, headers=bearer(accountant))
    assert created.status_code == 200, created.text
    invoice_id = created.json()["id"]
    assert created.json()["status"] == "draft"
    assert created.json()["total_paise"] == price

    submitted = auth_client.post(
        f"/billing/invoices/{invoice_id}/submit", headers=bearer(accountant)
    )
    assert submitted.status_code == 200, submitted.text
    assert submitted.json()["status"] == "pending_accountant"

    issued = auth_client.post(f"/billing/invoices/{invoice_id}/issue", headers=bearer(accountant))
    assert issued.status_code == 200, issued.text
    assert issued.json()["status"] == "issued"
    assert issued.json()["accountant_id"]

    listed = auth_client.get(
        "/billing/invoices", params={"booking_id": str(booking_id)}, headers=bearer(accountant)
    )
    assert [row["id"] for row in listed.json()] == [invoice_id]


def test_invoice_mutations_require_billing_permission(
    auth_client: TestClient,
    make_user,
    login,
    db_factory: sessionmaker[Session],
) -> None:
    booking_id, price = seed(db_factory)
    agent = login_as(login, auth_client, make_user, "agent")
    denied = auth_client.post(
        "/billing/invoices",
        json={
            "booking_id": str(booking_id),
            "kind": "proforma",
            "series": SERIES,
            "financial_year": FY,
            "lines": [
                {
                    "kind": "customer_receipt",
                    "amount_paise": price,
                    "currency": "INR",
                    "source_type": "payment_link",
                }
            ],
        },
        headers=bearer(agent),
    )
    assert denied.status_code == 403
