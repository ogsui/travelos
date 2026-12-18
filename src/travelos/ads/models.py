"""Ads campaigns, creatives, recorded spend and human budget changes (031a)."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    CHAR,
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from travelos.core.db import BaseTable

_PLATFORMS = "'google', 'meta'"
_STATUSES = "'draft', 'pending_approval', 'approved', 'active', 'paused', 'rejected'"
_KINDS = "'text', 'image_ref'"
_CHANGE_STATUSES = "'pending', 'applied'"


class AdCampaign(BaseTable):
    __tablename__ = "ad_campaigns"

    platform: Mapped[str] = mapped_column(String(20), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    objective: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="draft", server_default="draft"
    )
    daily_cap_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    monthly_cap_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(CHAR(3), nullable=False)
    approval_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("approval_requests.id", ondelete="SET NULL"),
        unique=True,
    )
    external_ref: Mapped[str | None] = mapped_column(String(200))
    created_by: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )

    __table_args__ = (
        CheckConstraint(f"platform IN ({_PLATFORMS})", name="ck_ad_campaigns_platform"),
        CheckConstraint(f"status IN ({_STATUSES})", name="ck_ad_campaigns_status"),
        CheckConstraint("daily_cap_paise > 0", name="ck_ad_campaigns_daily_cap"),
        CheckConstraint("monthly_cap_paise > 0", name="ck_ad_campaigns_monthly_cap"),
        CheckConstraint(
            "monthly_cap_paise >= daily_cap_paise", name="ck_ad_campaigns_monthly_covers_daily"
        ),
        CheckConstraint("length(currency) = 3", name="ck_ad_campaigns_currency"),
        UniqueConstraint("tenant_id", "platform", "name", name="uq_ad_campaigns_name"),
        Index("ix_ad_campaigns_tenant_status", "tenant_id", "status"),
    )


class AdCreative(BaseTable):
    __tablename__ = "ad_creatives"

    campaign_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("ad_campaigns.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    copy: Mapped[str | None] = mapped_column(Text)
    asset_ref: Mapped[str | None] = mapped_column(String(500))
    created_by: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )

    __table_args__ = (
        CheckConstraint(f"kind IN ({_KINDS})", name="ck_ad_creatives_kind"),
        CheckConstraint("kind <> 'text' OR length(btrim(copy)) > 0", name="ck_ad_creatives_text"),
        CheckConstraint(
            "kind <> 'image_ref' OR length(btrim(asset_ref)) > 0",
            name="ck_ad_creatives_asset",
        ),
        Index("ix_ad_creatives_campaign", "campaign_id"),
    )


class AdSpend(BaseTable):
    __tablename__ = "ad_spend"

    campaign_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("ad_campaigns.id", ondelete="CASCADE"), nullable=False
    )
    amount_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(CHAR(3), nullable=False)
    external_ref: Mapped[str] = mapped_column(String(200), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        CheckConstraint("amount_paise >= 0", name="ck_ad_spend_amount"),
        CheckConstraint("length(currency) = 3", name="ck_ad_spend_currency"),
        UniqueConstraint("tenant_id", "campaign_id", "external_ref", name="uq_ad_spend_ref"),
        Index("ix_ad_spend_campaign_occurred", "campaign_id", "occurred_at"),
    )


class AdBudgetChange(BaseTable):
    """A human-recorded budget change; the system never increases a budget itself."""

    __tablename__ = "ad_budget_changes"

    campaign_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("ad_campaigns.id", ondelete="CASCADE"), nullable=False
    )
    previous_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    proposed_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(CHAR(3), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending", server_default="pending"
    )
    requested_by: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    owner_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    owner_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        CheckConstraint(f"status IN ({_CHANGE_STATUSES})", name="ck_ad_budget_changes_status"),
        CheckConstraint("proposed_paise > previous_paise", name="ck_ad_budget_changes_increase"),
        CheckConstraint(
            "status <> 'applied' OR (owner_id IS NOT NULL AND owner_at IS NOT NULL)",
            name="ck_ad_budget_changes_owner",
        ),
        CheckConstraint("length(currency) = 3", name="ck_ad_budget_changes_currency"),
        Index("ix_ad_budget_changes_campaign", "campaign_id", "status"),
    )


class AdAbTest(BaseTable):
    __tablename__ = "ad_ab_tests"

    campaign_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("ad_campaigns.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    variants: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="draft", server_default="draft"
    )
    approval_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("approval_requests.id", ondelete="SET NULL"),
        unique=True,
    )
    created_by: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('draft', 'pending_approval', 'running', 'stopped')",
            name="ck_ad_ab_tests_status",
        ),
        CheckConstraint("jsonb_array_length(variants) >= 2", name="ck_ad_ab_tests_variants"),
        UniqueConstraint("tenant_id", "campaign_id", "name", name="uq_ad_ab_tests_name"),
        Index("ix_ad_ab_tests_campaign", "campaign_id", "status"),
    )


class AdConversion(BaseTable):
    """One confirmed booking attributed to one campaign, uploaded only via mock."""

    __tablename__ = "ad_conversions"

    campaign_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("ad_campaigns.id", ondelete="CASCADE"), nullable=False
    )
    booking_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("bookings.id", ondelete="SET NULL"), nullable=False
    )
    value_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(CHAR(3), nullable=False)
    attribution_key: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending", server_default="pending"
    )
    external_ref: Mapped[str | None] = mapped_column(String(200))
    uploaded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )

    __table_args__ = (
        CheckConstraint("status IN ('pending', 'uploaded')", name="ck_ad_conversions_status"),
        CheckConstraint("value_paise >= 0", name="ck_ad_conversions_value"),
        CheckConstraint("length(currency) = 3", name="ck_ad_conversions_currency"),
        CheckConstraint(
            "status <> 'uploaded' OR (external_ref IS NOT NULL AND uploaded_at IS NOT NULL)",
            name="ck_ad_conversions_upload",
        ),
        UniqueConstraint("tenant_id", "booking_id", name="uq_ad_conversions_booking"),
        Index("ix_ad_conversions_campaign_status", "campaign_id", "status"),
    )


__all__ = [
    "AdAbTest",
    "AdBudgetChange",
    "AdCampaign",
    "AdConversion",
    "AdCreative",
    "AdSpend",
]
