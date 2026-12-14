"""Post-sales tables (task 024a). No money is paid and nothing is published here."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import CHAR, BigInteger, String, Text
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from travelos.core.db import BaseTable


class FeedbackRequest(BaseTable):
    __tablename__ = "feedback_requests"

    booking_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    channel: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    requested_by: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))
    approval_id: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))


class Testimonial(BaseTable):
    __tablename__ = "testimonials"

    customer_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    consent_ref: Mapped[str] = mapped_column(String(200), nullable=False)
    approval_id: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="draft")
    created_by: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))


class ReferralCode(BaseTable):
    __tablename__ = "referral_codes"

    customer_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    code: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active")
    created_by: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))


class RewardLedger(BaseTable):
    __tablename__ = "reward_ledger"

    referral_code_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    reason_code: Mapped[str] = mapped_column(String(80), nullable=False)
    amount_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(CHAR(3), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="requested")
    approval_id: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))
    requested_by: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))


__all__ = ["FeedbackRequest", "ReferralCode", "RewardLedger", "Testimonial"]
