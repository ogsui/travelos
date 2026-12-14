"""Outreach campaign tables (task 026a). No message is sent from this module."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import CHAR, Boolean, DateTime, String, Text
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from travelos.core.db import BaseTable


class OutreachControl(BaseTable):
    __tablename__ = "outreach_controls"

    global_stop: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    global_stop_reason: Mapped[str | None] = mapped_column(String(120))
    cold_outreach_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    updated_by: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))


class Campaign(BaseTable):
    __tablename__ = "campaigns"

    name: Mapped[str] = mapped_column(String(120), nullable=False)
    channel: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="draft")
    approval_id: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))
    created_by: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))


class CampaignTemplate(BaseTable):
    __tablename__ = "campaign_templates"

    campaign_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    variant: Mapped[str] = mapped_column(CHAR(1), nullable=False)
    template_key: Mapped[str] = mapped_column(String(80), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    approved_by: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    approved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class CampaignAudience(BaseTable):
    __tablename__ = "campaign_audiences"

    campaign_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    contact_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    customer_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="targeted")
    reason_code: Mapped[str | None] = mapped_column(String(80))


__all__ = ["Campaign", "CampaignAudience", "CampaignTemplate", "OutreachControl"]
