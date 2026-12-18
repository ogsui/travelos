"""Stored digests and approval-gated recommendations."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from travelos.core.db import BaseTable

_STATUSES = "'pending_approval', 'applied', 'rejected'"


class AnalyticsDigest(BaseTable):
    __tablename__ = "analytics_digests"

    period_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    period_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    metric_count: Mapped[int] = mapped_column(Integer, nullable=False)
    created_by: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )

    __table_args__ = (
        CheckConstraint("metric_count > 0", name="ck_analytics_digests_metric_count"),
        Index("ix_analytics_digests_period", "tenant_id", "period_end"),
    )


class AnalyticsRecommendation(BaseTable):
    __tablename__ = "analytics_recommendations"

    kind: Mapped[str] = mapped_column(String(80), nullable=False)
    reason_codes: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    metric_refs: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending_approval", server_default="pending_approval"
    )
    approval_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("approval_requests.id", ondelete="SET NULL"),
        unique=True,
    )
    applied_by: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    applied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )

    __table_args__ = (
        CheckConstraint(f"status IN ({_STATUSES})", name="ck_analytics_recommendations_status"),
        CheckConstraint(
            "status <> 'applied' OR (applied_by IS NOT NULL AND applied_at IS NOT NULL)",
            name="ck_analytics_recommendations_applied",
        ),
        Index("ix_analytics_recommendations_status", "tenant_id", "status"),
    )


__all__ = ["AnalyticsDigest", "AnalyticsRecommendation"]
