"""Idempotent accounting exports and payments-vs-supplier reconciliation."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from sqlalchemy import select

from travelos.accounting.adapters import MockWorkbook
from travelos.accounting.models import AccountingExport
from travelos.accounting.service import AccountingService
from travelos.billing.models import Invoice
from travelos.booking.models import Booking, SupplierPayment
from travelos.core.db import DEFAULT_TENANT_ID
from travelos.payments.models import PaymentEvent, PaymentLink, PaymentSchedule
from travelos.quotes.records import QuoteRecord

pytestmark = pytest.mark.integration

NOW = datetime(2026, 12, 17, 9, 0, tzinfo=UTC)
PERIOD = "2026-12"


def booking(db) -> Booking:
    quote = QuoteRecord(
        tenant_id=DEFAULT_TENANT_ID,
        current_revision=1,
        state="DRAFT",
        expires_at=NOW,
    )
    db.add(quote)
    db.flush()
    row = Booking(
        tenant_id=DEFAULT_TENANT_ID,
        quote_id=quote.id,
        revision_number=1,
        supplier="Synthetic Supplier",
        offer_id="synthetic-offer",
        traveller_count=2,
        total_paise=200_000,
        currency="INR",
    )
    db.add(row)
    db.flush()
    return row


def test_invoice_export_is_idempotent(db_factory, make_user) -> None:
    user = make_user()
    adapter = MockWorkbook()
    with db_factory() as db:
        service = AccountingService(db)
        row = booking(db)
        invoice = Invoice(
            tenant_id=DEFAULT_TENANT_ID,
            booking_id=row.id,
            series="SYN",
            financial_year="2026-27",
            number=1,
            kind="tax",
            status="issued",
            total_paise=200_000,
            currency="INR",
            lines=[],
            issued_at=NOW,
            accountant_id=user.id,
        )
        db.add(invoice)
        db.flush()

        first = service.export_invoice(invoice.id, exporter=adapter, created_by=user.id)
        replay = service.export_invoice(invoice.id, exporter=adapter, created_by=user.id)
        assert first.id == replay.id
        assert first.external_ref == replay.external_ref
        assert len(adapter.writes) == 1
        assert len(db.execute(select(AccountingExport.id)).scalars().all()) == 1


def test_period_exports_and_reconciliation_are_idempotent(db_factory, make_user) -> None:
    user = make_user()
    adapter = MockWorkbook()
    with db_factory() as db:
        service = AccountingService(db)
        row = booking(db)
        schedule = PaymentSchedule(
            tenant_id=DEFAULT_TENANT_ID,
            quote_id=row.quote_id,
            currency="INR",
            total_paise=200_000,
            items=[],
            status="active",
        )
        db.add(schedule)
        db.flush()
        link = PaymentLink(
            tenant_id=DEFAULT_TENANT_ID,
            schedule_id=schedule.id,
            gateway_ref="synthetic-link",
            status="paid",
        )
        db.add(link)
        db.flush()
        db.add(
            PaymentEvent(
                tenant_id=DEFAULT_TENANT_ID,
                link_id=link.id,
                event_id="synthetic-event",
                status="paid",
                occurred_at=NOW,
                payload_hash="a" * 64,
                decision="applied",
            )
        )
        db.add(
            SupplierPayment(
                tenant_id=DEFAULT_TENANT_ID,
                booking_id=row.id,
                supplier="Synthetic Supplier",
                amount_paise=120_000,
                currency="INR",
                reference="synthetic-supplier-ref",
                recorded_by=user.id,
                created_at=NOW,
            )
        )
        db.flush()

        first = service.export_period("monthly_pack", PERIOD, exporter=adapter, created_by=user.id)
        replay = service.export_period("monthly_pack", PERIOD, exporter=adapter, created_by=user.id)
        assert first.id == replay.id

        recon = service.reconciliation(PERIOD, exporter=adapter, created_by=user.id)
        again = service.reconciliation(PERIOD, exporter=adapter, created_by=user.id)
        assert recon.id == again.id
        rows = [call.rows for call in adapter.writes if call.kind == "reconciliation"]
        assert len(rows) == 1
        assert rows[0][0]["currency"] == "INR"
        assert rows[0][0]["customer_paise"] == 200_000
        assert rows[0][0]["supplier_paise"] == 120_000
        assert rows[0][0]["difference_paise"] == 80_000
