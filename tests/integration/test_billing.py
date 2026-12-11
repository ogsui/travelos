"""Integration tests for the billing ledger and gapless numbering (task 021a).

All series, amounts and references are synthetic. No real invoice is issued.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from uuid import UUID

import pytest
from quote_fixtures import make_quote_for, make_user
from sqlalchemy import select, text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session, sessionmaker

from travelos.billing.models import Invoice, InvoiceSeries
from travelos.billing.service import (
    BillingConfigError,
    BillingService,
    BillingTotalMismatch,
    LedgerLine,
)
from travelos.booking.models import Booking
from travelos.core.db import DEFAULT_TENANT_ID
from travelos.core.errors import AppendOnlyError
from travelos.pricing.store import PricingStore
from travelos.quotes.store import QuoteStore

SERIES = "SYN-INV"
FY = "2026-27"


def seed_series(db_factory: sessionmaker[Session]) -> None:
    with db_factory() as db:
        db.add(
            InvoiceSeries(
                tenant_id=DEFAULT_TENANT_ID, series=SERIES, financial_year=FY, last_number=0
            )
        )
        db.commit()


def allocate(db_factory: sessionmaker[Session]) -> int:
    with db_factory() as db:
        number = BillingService(db).next_number(series=SERIES, financial_year=FY)
        db.commit()
        return number


def seed_booking(db: Session, quote_id: UUID) -> Booking:
    row = Booking(
        tenant_id=DEFAULT_TENANT_ID,
        quote_id=quote_id,
        revision_number=1,
        supplier="MockAir",
        offer_id="offer-synthetic",
        traveller_count=2,
        total_paise=100_000,
        currency="INR",
        state="CONFIRMED",
    )
    db.add(row)
    db.flush()
    return row


def test_numbering_is_gapless_under_concurrency(db_factory: sessionmaker[Session]) -> None:
    seed_series(db_factory)
    with ThreadPoolExecutor(max_workers=4) as pool:
        numbers = list(pool.map(lambda _: allocate(db_factory), range(20)))

    assert sorted(numbers) == list(range(1, 21))


def test_missing_series_fails_closed(db: Session) -> None:
    with pytest.raises(BillingConfigError):
        BillingService(db).next_number(series="UNKNOWN", financial_year=FY)


def test_ledger_is_append_only_and_totals_match_the_calculation(db: Session) -> None:
    quote = make_quote_for(db, None)
    user = make_user(db)
    booking = seed_booking(db, quote.id)
    view = QuoteStore(db).load(quote.id)
    calculation = PricingStore(db).get_calculation(view.current.price_calculation_id)
    assert calculation is not None
    customer_price = calculation.outputs["customer_price"]["paise"]

    target = BillingService(db)
    lines = (
        LedgerLine("customer_receipt", customer_price, "INR", "payment_link", booking.id),
        LedgerLine("supplier_cost", 100_000, "INR", "booking", booking.id),
        LedgerLine("tax", 0, "INR", "calculation", booking.id),
    )
    entries = target.record_ledger(booking_id=booking.id, lines=lines, recorded_by=user.id)

    assert target.verify_totals(quote_id=quote.id, lines=lines) == customer_price
    assert len(entries) == 3
    with pytest.raises(BillingTotalMismatch):
        target.verify_totals(
            quote_id=quote.id,
            lines=(LedgerLine("customer_receipt", customer_price + 1, "INR", "payment_link"),),
        )

    with pytest.raises(AppendOnlyError):
        entries[0].amount_paise += 1
        db.flush()


def test_database_trigger_blocks_raw_ledger_updates(db_factory: sessionmaker[Session]) -> None:
    with db_factory() as db:
        quote = make_quote_for(db, None)
        user = make_user(db)
        booking = seed_booking(db, quote.id)
        BillingService(db).record_ledger(
            booking_id=booking.id,
            lines=(LedgerLine("customer_receipt", 100, "INR", "manual"),),
            recorded_by=user.id,
        )
        db.commit()
        ledger_id = db.execute(text("SELECT id FROM ledger_entries LIMIT 1")).scalar_one()

    with db_factory() as db, pytest.raises(ProgrammingError):
        db.execute(
            text("UPDATE ledger_entries SET amount_paise = 1 WHERE id = :id"),
            {"id": ledger_id},
        )
        db.commit()


def test_invoice_issue_void_and_immutability(db: Session) -> None:
    db.add(InvoiceSeries(tenant_id=DEFAULT_TENANT_ID, series=SERIES, financial_year=FY))
    db.flush()
    quote = make_quote_for(db, None)
    user = make_user(db)
    booking = seed_booking(db, quote.id)
    calculation = PricingStore(db).get_calculation(
        QuoteStore(db).load(quote.id).current.price_calculation_id
    )
    assert calculation is not None
    price = calculation.outputs["customer_price"]["paise"]

    target = BillingService(db)
    invoice = target.create_invoice(
        booking_id=booking.id,
        kind="proforma",
        lines=(LedgerLine("customer_receipt", price, "INR", "payment_link"),),
        series=SERIES,
        financial_year=FY,
        requested_by=user.id,
    )
    assert invoice.number == 1
    assert invoice.status == "draft"

    assert target.submit_invoice(invoice.id, requested_by=user.id).status == "pending_accountant"
    issued = target.issue_invoice(invoice.id, accountant_id=user.id)
    assert issued.status == "issued"
    assert issued.accountant_id == user.id
    assert issued.issued_at is not None

    pdf = target.render_invoice(invoice.id, renderer=lambda _html: b"%PDF-1.4 fixture")
    assert pdf.startswith(b"%PDF")

    voided = target.void_invoice(invoice.id, reason_code="synthetic_cancellation", actor_id=user.id)
    assert voided.status == "void"
    credit = list(db.execute(select(Invoice).where(Invoice.kind == "credit_note")).scalars())
    assert len(credit) == 1
    assert credit[0].status == "draft"
    assert credit[0].number == 2

    with pytest.raises((AppendOnlyError, ProgrammingError)):
        issued.total_paise += 1
        db.flush()
