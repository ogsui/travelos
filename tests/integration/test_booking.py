"""Integration tests for mock-only booking orchestration (task 020a).

The fake adapter counts supplier calls and deduplicates by idempotency key, so a
retried worker cannot create a second booking. No real supplier is contacted.
"""

from __future__ import annotations

from datetime import timedelta

import pytest
from quote_fixtures import NOW, make_quote_for, make_user, sample_offer
from sqlalchemy import select
from sqlalchemy.orm import Session

from travelos.booking.models import SupplierPayment
from travelos.booking.service import (
    BookingConfigError,
    BookingConfirmationError,
    BookingService,
    SupplierBookingError,
)
from travelos.core.models import HumanTask
from travelos.suppliers.models import Booking, BookingRequest, Hold, HoldRequest

SUPPLIER = "MockAir"


class FakeSupplier:
    """In-memory supplier with idempotency-key deduplication and call counts."""

    def __init__(self) -> None:
        self.hold_calls = 0
        self.book_calls = 0
        self.holds: dict[str, Hold] = {}
        self.bookings: dict[str, Booking] = {}

    def hold(self, request: HoldRequest) -> Hold:
        self.hold_calls += 1
        existing = self.holds.get(request.idempotency_key)
        if existing is not None:
            return existing
        offer = sample_offer()
        hold = Hold(
            supplier=SUPPLIER,
            hold_id=f"hold-{request.idempotency_key}",
            offer=offer,
            traveller_count=request.traveller_count,
            created_at=NOW,
            expires_at=NOW + timedelta(minutes=15),
        )
        self.holds[request.idempotency_key] = hold
        return hold

    def book(self, request: BookingRequest) -> Booking:
        self.book_calls += 1
        existing = self.bookings.get(request.idempotency_key)
        if existing is not None:
            return existing
        booking = Booking(
            supplier=SUPPLIER,
            booking_ref=f"booking-{request.idempotency_key}",
            hold_id=request.hold_id,
            offer_id=f"offer-{request.idempotency_key}",
            traveller_count=2,
            currency="INR",
            net_paise=100_000,
            taxes_paise=0,
            fare_rules=sample_offer().fare_rules,
            state="confirmed",
            booked_at=NOW,
        )
        self.bookings[request.idempotency_key] = booking
        return booking


def prepared(db: Session) -> tuple[BookingService, object, int]:
    quote = make_quote_for(db, None)
    user = make_user(db)
    target = BookingService(db)
    row = target.create(
        quote_id=quote.id,
        supplier=SUPPLIER,
        offer_id="offer-1",
        traveller_count=2,
        requested_by=user.id,
    )
    db.flush()
    return target, row, user.id


def test_confirmation_is_a_locked_human_step(db: Session) -> None:
    target, row, user_id = prepared(db)
    adapter = FakeSupplier()

    with pytest.raises(BookingConfirmationError):
        target.ticket(row.id, adapter=adapter, idempotency_key="key-1")

    confirmed = target.confirm(row.id, confirmed_by=user_id, now=NOW)
    assert confirmed.state == "REVALIDATING"
    assert confirmed.confirmed_by == user_id
    assert confirmed.confirmed_at == NOW


def test_revalidation_needs_a_tolerance_and_blocks_large_moves(db: Session) -> None:
    target, row, user_id = prepared(db)
    target.confirm(row.id, confirmed_by=user_id, now=NOW)

    with pytest.raises(BookingConfigError):
        target.revalidate(row.id, current_total_paise=row.total_paise, tolerance_paise=None)

    moved = row.total_paise + 5_000
    blocked = target.revalidate(row.id, current_total_paise=moved, tolerance_paise=1_000, now=NOW)
    assert blocked.state == "REVALIDATING"
    tasks = list(
        db.execute(select(HumanTask).where(HumanTask.task_type == "booking.price_moved")).scalars()
    )
    assert len(tasks) == 1
    target.revalidate(row.id, current_total_paise=moved, tolerance_paise=1_000, now=NOW)
    assert len(list(db.execute(select(HumanTask)).scalars())) == 1

    allowed = target.revalidate(
        row.id, current_total_paise=row.total_paise + 500, tolerance_paise=1_000, now=NOW
    )
    assert allowed.state == "HELD"


def test_hold_and_ticket_are_idempotent_even_after_a_failed_attempt(db: Session) -> None:
    target, row, user_id = prepared(db)
    target.confirm(row.id, confirmed_by=user_id, now=NOW)
    target.revalidate(row.id, current_total_paise=row.total_paise, tolerance_paise=0, now=NOW)
    adapter = FakeSupplier()

    first = target.hold(row.id, adapter=adapter, idempotency_key="hold-key-1")
    second = target.hold(row.id, adapter=adapter, idempotency_key="hold-key-1")
    assert first == second
    assert adapter.hold_calls == 1

    booked = target.ticket(row.id, adapter=adapter, idempotency_key="ticket-key-1")
    repeated = target.ticket(row.id, adapter=adapter, idempotency_key="ticket-key-1")
    assert booked == repeated
    assert adapter.book_calls == 1
    assert len(adapter.bookings) == 1
    assert target.booking(row.id).state == "CONFIRMED"


def test_a_crashed_worker_retry_does_not_double_book(db: Session) -> None:
    target, row, user_id = prepared(db)
    target.confirm(row.id, confirmed_by=user_id, now=NOW)
    target.revalidate(row.id, current_total_paise=row.total_paise, tolerance_paise=0, now=NOW)
    adapter = FakeSupplier()
    target.hold(row.id, adapter=adapter, idempotency_key="hold-crash-key")

    original_book = adapter.book
    calls = 0

    def flaky(request: BookingRequest) -> Booking:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError("worker crashed after the supplier accepted the booking")
        return original_book(request)

    adapter.book = flaky  # type: ignore[method-assign]
    with pytest.raises(RuntimeError):
        target.ticket(row.id, adapter=adapter, idempotency_key="ticket-crash-key")

    target.ticket(row.id, adapter=adapter, idempotency_key="ticket-crash-key")
    assert len(adapter.bookings) == 1
    assert target.booking(row.id).state == "CONFIRMED"


def test_partial_failure_escalates_to_a_human(db: Session) -> None:
    target, row, user_id = prepared(db)
    target.confirm(row.id, confirmed_by=user_id, now=NOW)
    target.revalidate(row.id, current_total_paise=row.total_paise, tolerance_paise=0, now=NOW)
    adapter = FakeSupplier()
    target.hold(row.id, adapter=adapter, idempotency_key="hold-partial-key")

    def fails(_request: BookingRequest) -> Booking:
        raise SupplierBookingError("supplier_timeout")

    adapter.book = fails  # type: ignore[method-assign]
    result = target.ticket(row.id, adapter=adapter, idempotency_key="ticket-partial-key")

    assert result["state"] == "NEEDS_HUMAN"
    assert target.booking(row.id).state == "NEEDS_HUMAN"
    tasks = list(
        db.execute(
            select(HumanTask).where(HumanTask.task_type == "booking.partial_failure")
        ).scalars()
    )
    assert len(tasks) == 1
    assert "supplier_timeout" in tasks[0].title


def test_documents_and_supplier_funding_are_human_records(db: Session) -> None:
    target, row, user_id = prepared(db)
    target.confirm(row.id, confirmed_by=user_id, now=NOW)
    target.revalidate(row.id, current_total_paise=row.total_paise, tolerance_paise=0, now=NOW)
    adapter = FakeSupplier()
    target.hold(row.id, adapter=adapter, idempotency_key="hold-docs-key")
    target.ticket(row.id, adapter=adapter, idempotency_key="ticket-docs-key")

    stored = target.attach_documents(
        row.id, ticket_ref="TICKET-SYNTH-1", voucher_ref="VOUCHER-SYNTH-1", recorded_by=user_id
    )
    assert stored.ticket_ref == "TICKET-SYNTH-1"
    assert stored.voucher_ref == "VOUCHER-SYNTH-1"

    payment = target.record_supplier_payment(
        row.id,
        amount_paise=100_000,
        currency=stored.currency,
        reference="manual-transfer-synthetic",
        recorded_by=user_id,
    )
    assert payment.recorded_by == user_id
    assert payment.supplier == SUPPLIER
    assert list(db.execute(select(SupplierPayment)).scalars()) == [payment]
