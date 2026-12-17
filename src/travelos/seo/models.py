"""SEO page and source tables (task 030). Nothing is published from here."""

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
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from travelos.core.db import BaseTable

_KINDS = "'destination_guide', 'faq', 'visa', 'legal', 'other'"
_STATUSES = (
    "'draft', 'pending_fact_check', 'fact_checked', 'pending_approval', 'published', 'rejected'"
)
_SOURCE_KINDS = "'official', 'supplier', 'kb', 'owner'"


class SeoPage(BaseTable):
    """A sourced page; every state change is audited by the service."""

    __tablename__ = "seo_pages"

    idea_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("content_ideas.id", ondelete="SET NULL")
    )
    slug: Mapped[str] = mapped_column(String(200), nullable=False)
    kind: Mapped[str] = mapped_column(String(24), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="draft", server_default="draft"
    )
    source_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    quality_threshold_bps: Mapped[int] = mapped_column(
        Integer, nullable=False, default=8000, server_default="8000"
    )
    min_words: Mapped[int] = mapped_column(
        Integer, nullable=False, default=200, server_default="200"
    )
    fact_check_by: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    fact_check_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    staff_verified_by: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    staff_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    approval_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("approval_requests.id", ondelete="SET NULL"),
        unique=True,
    )
    near_duplicate_of: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("seo_pages.id", ondelete="SET NULL")
    )
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    next_review_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    review_interval_days: Mapped[int] = mapped_column(
        Integer, nullable=False, default=90, server_default="90"
    )
    created_by: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )

    __table_args__ = (
        CheckConstraint(f"kind IN ({_KINDS})", name="ck_seo_pages_kind"),
        CheckConstraint(f"status IN ({_STATUSES})", name="ck_seo_pages_status"),
        CheckConstraint("source_count >= 0", name="ck_seo_pages_source_count"),
        CheckConstraint(
            "status NOT IN ('pending_approval', 'published') OR source_count > 0",
            name="ck_seo_pages_sources_required",
        ),
        CheckConstraint(
            "status <> 'published' OR fact_check_at IS NOT NULL",
            name="ck_seo_pages_fact_checked",
        ),
        CheckConstraint(
            "kind NOT IN ('visa', 'legal') OR staff_verified_at IS NOT NULL "
            "OR status <> 'published'",
            name="ck_seo_pages_staff_verified",
        ),
        CheckConstraint("review_interval_days >= 1", name="ck_seo_pages_review_interval"),
        CheckConstraint("quality_threshold_bps BETWEEN 1 AND 10000", name="ck_seo_pages_threshold"),
        UniqueConstraint("tenant_id", "slug", name="uq_seo_pages_tenant_slug"),
        Index("ix_seo_pages_tenant_status", "tenant_id", "status"),
        Index("ix_seo_pages_tenant_kind", "tenant_id", "kind"),
        Index("ix_seo_pages_review_due", "tenant_id", "next_review_at"),
    )


class SeoSource(BaseTable):
    """One cited source for a page. Verification is recorded, never assumed."""

    __tablename__ = "seo_sources"

    page_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("seo_pages.id", ondelete="CASCADE"), nullable=False
    )
    ref: Mapped[str] = mapped_column(String(500), nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    verified_by: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint(f"kind IN ({_SOURCE_KINDS})", name="ck_seo_sources_kind"),
        UniqueConstraint("tenant_id", "page_id", "ref", name="uq_seo_sources_page_ref"),
        Index("ix_seo_sources_page", "page_id"),
    )


__all__ = ["SeoPage", "SeoSource"]
