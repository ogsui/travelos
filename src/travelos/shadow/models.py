"""Shadow-run intake, staff feedback, weekly reports and go/no-go sign-off."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    CHAR,
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    event,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Mapped, Mapper, mapped_column

from travelos.core.db import BaseTable
from travelos.core.errors import AppendOnlyError
from travelos.security.encryption import EncryptedString

_CHANNELS = (
    "'whatsapp', 'email', 'sms', 'phone', 'instagram', 'facebook', 'google_business', 'web_form'"
)
_INTAKE_METHODS = "'forwarded', 'mirror'"
_ACCURACY = "'accurate', 'minor_edits', 'major_edits', 'incorrect', 'not_used'"
_DECISIONS = "'go', 'no_go'"


class ShadowIntake(BaseTable):
    """One real inquiry copied into the read-only shadow run."""

    __tablename__ = "shadow_intakes"

    channel: Mapped[str] = mapped_column(String(20), nullable=False)
    external_id: Mapped[str] = mapped_column(String(255), nullable=False)
    intake_method: Mapped[str] = mapped_column(String(20), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    received_by: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    message_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("messages.id", ondelete="RESTRICT"),
        nullable=False,
    )
    inquiry_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("inquiries.id", ondelete="RESTRICT"),
        nullable=False,
    )

    __table_args__ = (
        CheckConstraint(f"channel IN ({_CHANNELS})", name="channel"),
        CheckConstraint(f"intake_method IN ({_INTAKE_METHODS})", name="intake_method"),
        UniqueConstraint("tenant_id", "channel", "external_id", name="uq_shadow_intakes_external"),
        UniqueConstraint("tenant_id", "message_id", name="uq_shadow_intakes_message"),
        UniqueConstraint("tenant_id", "inquiry_id", name="uq_shadow_intakes_inquiry"),
        Index("ix_shadow_intakes_tenant_occurred", "tenant_id", "occurred_at"),
    )


class ShadowFeedback(BaseTable):
    """Staff feedback for one shadow intake; free text is encrypted at rest."""

    __tablename__ = "shadow_feedback"

    intake_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("shadow_intakes.id", ondelete="RESTRICT"),
        nullable=False,
    )
    accuracy: Mapped[str] = mapped_column(String(20), nullable=False)
    actual_action: Mapped[str] = mapped_column(EncryptedString(), nullable=False)
    changed_what: Mapped[str | None] = mapped_column(EncryptedString(), nullable=True)
    change_reason: Mapped[str | None] = mapped_column(EncryptedString(), nullable=True)
    near_miss: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    near_miss_detail: Mapped[str | None] = mapped_column(EncryptedString(), nullable=True)
    staff_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    system_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    staff_total_paise: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    system_total_paise: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    currency: Mapped[str | None] = mapped_column(CHAR(3), nullable=True)
    staff_user_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        CheckConstraint(f"accuracy IN ({_ACCURACY})", name="accuracy"),
        CheckConstraint("staff_minutes >= 0", name="staff_minutes_non_negative"),
        CheckConstraint(
            "system_seconds IS NULL OR system_seconds >= 0",
            name="system_seconds_non_negative",
        ),
        CheckConstraint(
            "staff_total_paise IS NULL OR staff_total_paise >= 0",
            name="staff_total_non_negative",
        ),
        CheckConstraint(
            "system_total_paise IS NULL OR system_total_paise >= 0",
            name="system_total_non_negative",
        ),
        CheckConstraint(
            "(staff_total_paise IS NULL) = (system_total_paise IS NULL)",
            name="totals_pair",
        ),
        CheckConstraint(
            "(staff_total_paise IS NULL) = (currency IS NULL)",
            name="currency_pair",
        ),
        CheckConstraint(
            "currency IS NULL OR currency ~ '^[A-Z]{3}$'",
            name="currency_format",
        ),
        CheckConstraint(
            "(changed_what IS NULL) = (change_reason IS NULL)",
            name="changed_pair",
        ),
        CheckConstraint(
            "(near_miss AND near_miss_detail IS NOT NULL) OR "
            "(NOT near_miss AND near_miss_detail IS NULL)",
            name="near_miss_detail",
        ),
        UniqueConstraint("tenant_id", "intake_id", name="uq_shadow_feedback_intake"),
        Index("ix_shadow_feedback_tenant_recorded", "tenant_id", "recorded_at"),
    )


class ShadowWeeklyReport(BaseTable):
    """One stored weekly review; markdown content is encrypted, summary is aggregate only."""

    __tablename__ = "shadow_weekly_reports"

    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    content: Mapped[str] = mapped_column(EncryptedString(), nullable=False)
    summary: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    generated_by: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        CheckConstraint("EXTRACT(ISODOW FROM period_start) = 1", name="period_start_monday"),
        CheckConstraint("period_end = period_start + 7", name="period_seven_days"),
        UniqueConstraint("tenant_id", "period_start", name="uq_shadow_weekly_reports_period"),
    )


class ShadowGoNoGo(BaseTable):
    """Append-only owner sign-off record. History is never mutated."""

    __tablename__ = "shadow_go_no_go"

    decision: Mapped[str] = mapped_column(String(10), nullable=False)
    checklist: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    notes: Mapped[str | None] = mapped_column(EncryptedString(), nullable=True)
    signed_by: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    signed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        CheckConstraint(f"decision IN ({_DECISIONS})", name="decision"),
        CheckConstraint(
            "decision <> 'go' OR checklist ->> 'ready' = 'true'",
            name="go_requires_ready",
        ),
        Index("ix_shadow_go_no_go_tenant_signed", "tenant_id", "signed_at"),
    )


def _block_update(
    _mapper: Mapper[ShadowGoNoGo], _connection: Connection, _target: ShadowGoNoGo
) -> None:
    raise AppendOnlyError("shadow_go_no_go is append-only: UPDATE is forbidden")


def _block_delete(
    _mapper: Mapper[ShadowGoNoGo], _connection: Connection, _target: ShadowGoNoGo
) -> None:
    raise AppendOnlyError("shadow_go_no_go is append-only: DELETE is forbidden")


event.listen(ShadowGoNoGo, "before_update", _block_update)
event.listen(ShadowGoNoGo, "before_delete", _block_delete)


__all__ = ["ShadowFeedback", "ShadowGoNoGo", "ShadowIntake", "ShadowWeeklyReport"]
