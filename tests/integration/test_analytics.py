"""Analytics marts: ledger parity and role-based margin visibility."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from travelos.billing.models import LedgerEntry
from travelos.booking.models import Booking
from travelos.core.db import DEFAULT_TENANT_ID
from travelos.inquiry.attribution import LeadAttribution
from travelos.inquiry.attribution_service import LeadAttributionService
from travelos.inquiry.models import Inquiry, RequirementRow
from travelos.quotes.records import QuoteRecord

pytestmark = pytest.mark.integration


def seed_facts(db_factory) -> None:
    with db_factory() as db:
        quote = QuoteRecord(
            tenant_id=DEFAULT_TENANT_ID,
            current_revision=1,
            state="DRAFT",
            expires_at=datetime.now(UTC) + timedelta(days=1),
        )
        db.add(quote)
        db.flush()
        booking = Booking(
            tenant_id=DEFAULT_TENANT_ID,
            quote_id=quote.id,
            revision_number=1,
            supplier="Synthetic Supplier",
            offer_id="synthetic-offer",
            traveller_count=2,
            total_paise=200_000,
            currency="INR",
        )
        db.add(booking)
        db.flush()
        booking_id = booking.id
        for kind, amount in (
            ("customer_receipt", 200_000),
            ("supplier_cost", 120_000),
            ("margin", 80_000),
        ):
            db.add(
                LedgerEntry(
                    tenant_id=DEFAULT_TENANT_ID,
                    booking_id=booking_id,
                    kind=kind,
                    amount_paise=amount,
                    currency="INR",
                    source_type="package",
                )
            )
        inquiry = Inquiry(
            tenant_id=DEFAULT_TENANT_ID,
            state="PRICED",
            trip_type="package",
            urgency="normal",
        )
        db.add(inquiry)
        db.flush()
        db.add(
            RequirementRow(
                tenant_id=DEFAULT_TENANT_ID,
                inquiry_id=inquiry.id,
                version=1,
                data={"destinations": ["Placeholder Coast"], "trip_type": "package"},
                field_confidence={},
                source_spans={},
                missing_fields=[],
            )
        )
        LeadAttributionService().record(
            db,
            inquiry_id=inquiry.id,
            attribution=LeadAttribution(utm_source="google", utm_campaign="summer"),
        )
        db.commit()


def test_mart_totals_equal_ledger_totals(auth_client, login, db_factory, make_user) -> None:
    seed_facts(db_factory)
    user = make_user(email="accountant@example.test", role="accountant")
    headers = {"Authorization": f"Bearer {login(auth_client, user).json()['access_token']}"}

    response = auth_client.get("/analytics/summary", headers=headers)
    assert response.status_code == 200, response.text
    payload = response.json()

    with db_factory() as db:
        ledger_total = sum(
            db.execute(
                select(LedgerEntry.amount_paise).where(
                    LedgerEntry.kind == "customer_receipt",
                    LedgerEntry.tenant_id == DEFAULT_TENANT_ID,
                )
            ).scalars()
        )
    assert payload["revenue_paise"] == ledger_total
    assert payload["margin_paise"] == 80_000
    assert any(row["source"] == "google" and row["leads"] == 1 for row in payload["lead_sources"])
    assert any(row["name"] == "Placeholder Coast" for row in payload["destinations"])
    assert any(row["state"] == "PRICED" for row in payload["funnel"])


def test_margins_are_hidden_from_non_finance_roles(
    auth_client, login, db_factory, make_user
) -> None:
    seed_facts(db_factory)
    for role, visible in (("agent", False), ("accountant", True)):
        user = make_user(email=f"{role}@example.test", role=role)
        headers = {"Authorization": f"Bearer {login(auth_client, user).json()['access_token']}"}
        response = auth_client.get("/analytics/summary", headers=headers)
        assert response.status_code == 200
        payload = response.json()
        if visible:
            assert payload["margin_paise"] == 80_000
            assert payload["margin_bps"] is not None
        else:
            assert payload["margin_paise"] is None
            assert payload["margin_bps"] is None
            assert "margin" not in str(payload["product_mix"])
