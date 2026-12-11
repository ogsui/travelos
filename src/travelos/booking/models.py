"""Booking orchestration tables (task 020a). No real supplier data is stored."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from sqlalchemy import CHAR, BigInteger, DateTime, Integer, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from travelos.core.db import BaseTable


class BookingState(StrEnum):
    PENDING_CONFIRMATION = "PENDING_CONFIRMATION"
    REVALIDATING = "REVALIDATING"
    HELD = "HELD"
    TICKETING = "TICKETING"
    CONFIRMED = "CONFIRMED"
    FAILED_PARTIAL = "FAILED_PARTIAL"
    NEEDS_HUMAN = "NEEDS_HUMAN"
    CANCEL_REQUESTED = "CANCEL_REQUESTED"
    CANCELLED = "CANCELLED"


class Booking(BaseTable):
    __tablename__ = "bookings"

    quote_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    revision_number: Mapped[int] = mapped_column(Integer, nullable=False)
    supplier: Mapped[str] = mapped_column(String(120), nullable=False)
    offer_id: Mapped[str] = mapped_column(String(200), nullable=False)
    traveller_count: Mapped[int] = mapped_column(Integer, nullable=False)
    total_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(CHAR(3), nullable=False)
    state: Mapped[str] = mapped_column(
        String(24), nullable=False, default=BookingState.PENDING_CONFIRMATION.value
    )
    hold_ref: Mapped[str | None] = mapped_column(String(200))
    hold_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    booking_ref: Mapped[str | None] = mapped_column(String(200))
    ticket_ref: Mapped[str | None] = mapped_column(String(200))
    voucher_ref: Mapped[str | None] = mapped_column(String(200))
    confirmed_by: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SupplierPayment(BaseTable):
    __tablename__ = "supplier_payments"

    booking_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    supplier: Mapped[str] = mapped_column(String(120), nullable=False)
    amount_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(CHAR(3), nullable=False)
    reference: Mapped[str] = mapped_column(String(200), nullable=False)
    recorded_by: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))


class BookingAttempt(BaseTable):
    __tablename__ = "booking_attempts"

    booking_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    operation: Mapped[str] = mapped_column(String(20), nullable=False)
    key: Mapped[str] = mapped_column(String(200), nullable=False)
    result: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)


__all__ = ["Booking", "BookingAttempt", "BookingState", "SupplierPayment"]
