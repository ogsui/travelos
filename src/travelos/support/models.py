"""Support KB and request tables (task 023a)."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import CHAR, BigInteger, Boolean, DateTime, Integer, String, Text
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from travelos.core.db import BaseTable


class KbArticle(BaseTable):
    __tablename__ = "kb_articles"

    intent: Mapped[str] = mapped_column(String(40), nullable=False)
    question_key: Mapped[str] = mapped_column(String(120), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    source_ref: Mapped[str] = mapped_column(String(200), nullable=False)
    approved_by: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    approved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class SupportIncident(BaseTable):
    __tablename__ = "support_incidents"

    booking_id: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    signal_code: Mapped[str] = mapped_column(String(80), nullable=False)
    source_ref: Mapped[str] = mapped_column(String(200), nullable=False)
    severity: Mapped[str] = mapped_column(String(20), nullable=False, default="normal")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="open")
    detected_by: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))


class SupportRequest(BaseTable):
    __tablename__ = "support_requests"

    booking_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="requested")
    charge_paise: Mapped[int | None] = mapped_column(BigInteger)
    currency: Mapped[str | None] = mapped_column(CHAR(3))
    reason_code: Mapped[str] = mapped_column(String(80), nullable=False)
    requested_by: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))
    approval_id: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))


__all__ = ["KbArticle", "SupportIncident", "SupportRequest"]
