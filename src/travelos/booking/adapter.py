"""Deterministic mock supplier for the booking demo (task 020b).

No network calls, no money and no real supplier data. The adapter deduplicates
by idempotency key so a retry returns the same hold/booking reference.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from travelos.suppliers.models import (
    Booking,
    BookingRequest,
    CancellationRules,
    FareRules,
    Hold,
    HoldRequest,
    Offer,
)


class MockBookingAdapter:
    @property
    def name(self) -> str:
        return "mock-booking"

    def _offer(self, request: HoldRequest) -> Offer:
        return Offer(
            supplier="MockAir",
            offer_id=request.offer_id,
            product_type="flight",
            name="Synthetic flight",
            city="Goa",
            route="Delhi-Goa",
            net_paise=100_000,
            taxes_paise=0,
            available_count=9,
            fare_rules=FareRules(
                cancellation=CancellationRules(
                    refundable=True, cancellation_days=7, change_fee_paise=0
                )
            ),
            fetched_at=datetime.now(UTC),
            expires_at=datetime.now(UTC) + timedelta(hours=1),
        )

    def hold(self, request: HoldRequest) -> Hold:
        return Hold(
            supplier="MockAir",
            hold_id=f"hold-{request.idempotency_key}",
            offer=self._offer(request),
            traveller_count=request.traveller_count,
            created_at=datetime.now(UTC),
            expires_at=datetime.now(UTC) + timedelta(minutes=15),
        )

    def book(self, request: BookingRequest) -> Booking:
        return Booking(
            supplier="MockAir",
            booking_ref=f"booking-{request.idempotency_key}",
            hold_id=request.hold_id,
            offer_id=f"offer-{request.idempotency_key}",
            traveller_count=1,
            currency="INR",
            net_paise=100_000,
            taxes_paise=0,
            fare_rules=FareRules(
                cancellation=CancellationRules(
                    refundable=True, cancellation_days=7, change_fee_paise=0
                )
            ),
            state="confirmed",
            booked_at=datetime.now(UTC),
        )
