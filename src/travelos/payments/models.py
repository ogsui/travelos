"""Payment tables (task 019a). No card, bank or PAN data is stored anywhere."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from sqlalchemy import CHAR, BigInteger, CheckConstraint, DateTime, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from travelos.core.db import BaseTable

_CURRENCY_PATTERN = "^[A-Z]{3}$"


class ScheduleStatus(StrEnum):
    DRAFT = "draft"
    LINK_REQUESTED = "link_requested"
    ACTIVE = "active"
    CANCELLED = "cancelled"


class LinkStatus(StrEnum):
    PENDING_APPROVAL = "pending_approval"
    CREATED = "created"
    PAID = "paid"
    FAILED = "failed"
    REFUNDED = "refunded"
    EXPIRED = "expired"


class EventDecision(StrEnum):
    APPLIED = "applied"
    DUPLICATE = "duplicate"
    LATE = "late"


class PaymentSchedule(BaseTable):
    __tablename__ = "payment_schedules"

    quote_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    currency: Mapped[str] = mapped_column(CHAR(3), nullable=False)
    total_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    items: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default=ScheduleStatus.DRAFT.value
    )
    created_by: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))

    __table_args__ = (
        CheckConstraint("total_paise >= 0", name="ck_payment_schedules_total_non_negative"),
        CheckConstraint(f"currency ~ '{_CURRENCY_PATTERN}'", name="ck_payment_schedules_currency"),
    )


class PaymentLink(BaseTable):
    __tablename__ = "payment_links"

    schedule_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    approval_id: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))
    gateway_ref: Mapped[str] = mapped_column(String(120), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default=LinkStatus.PENDING_APPROVAL.value
    )
    url: Mapped[str | None] = mapped_column(String(500))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RefundStatus(StrEnum):
    REQUESTED = "requested"
    EXECUTED = "executed"


class PaymentEvent(BaseTable):
    __tablename__ = "payment_events"

    link_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    event_id: Mapped[str] = mapped_column(String(200), nullable=False)
    status: Mapped[str] = mapped_column(String(40), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    payload_hash: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    decision: Mapped[str] = mapped_column(String(20), nullable=False)


class RefundRequest(BaseTable):
    __tablename__ = "refund_requests"

    link_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    amount_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(CHAR(3), nullable=False)
    reason_code: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default=RefundStatus.REQUESTED.value
    )
    requested_by: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))
    executed_by: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))
    executed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


__all__ = [
    "EventDecision",
    "LinkStatus",
    "PaymentEvent",
    "PaymentLink",
    "PaymentSchedule",
    "RefundRequest",
    "RefundStatus",
    "ScheduleStatus",
]
