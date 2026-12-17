"""add SEO pages, sources and fact-check gates

Revision ID: 0040
Revises: 0039

A page cannot be published without cited sources and a recorded fact check.
Visa/legal pages additionally need a human staff verification. Nothing in this
migration publishes content or calls an external API.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0040"
down_revision: str | None = "0039"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TENANT_DEFAULT = sa.text("'00000000-0000-0000-0000-000000000001'::uuid")
_OLD_SOURCES = "'offer', 'festival', 'seasonality'"
_SOURCES = "'offer', 'festival', 'seasonality', 'search_console', 'inquiry'"
_KINDS = "'destination_guide', 'faq', 'visa', 'legal', 'other'"
_STATUSES = (
    "'draft', 'pending_fact_check', 'fact_checked', 'pending_approval', 'published', 'rejected'"
)
_SOURCE_KINDS = "'official', 'supplier', 'kb', 'owner'"


def _audit_columns() -> list[sa.Column]:
    return [
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            server_default=_TENANT_DEFAULT,
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    ]


def upgrade() -> None:
    op.drop_constraint("ck_content_ideas_source", "content_ideas", type_="check")
    op.create_check_constraint(
        "ck_content_ideas_source", "content_ideas", f"source_type IN ({_SOURCES})"
    )

    op.create_table(
        "seo_pages",
        *_audit_columns(),
        sa.Column(
            "idea_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("content_ideas.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("slug", sa.String(200), nullable=False),
        sa.Column("kind", sa.String(24), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("status", sa.String(20), server_default="draft", nullable=False),
        sa.Column("source_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column(
            "quality_threshold_bps", sa.Integer(), server_default=sa.text("8000"), nullable=False
        ),
        sa.Column("min_words", sa.Integer(), server_default=sa.text("200"), nullable=False),
        sa.Column(
            "fact_check_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("fact_check_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "staff_verified_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("staff_verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "approval_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("approval_requests.id", ondelete="SET NULL"),
            nullable=True,
            unique=True,
        ),
        sa.Column(
            "near_duplicate_of",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("seo_pages.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("next_review_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "review_interval_days", sa.Integer(), server_default=sa.text("90"), nullable=False
        ),
        sa.Column(
            "created_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.CheckConstraint(f"kind IN ({_KINDS})", name="ck_seo_pages_kind"),
        sa.CheckConstraint(f"status IN ({_STATUSES})", name="ck_seo_pages_status"),
        sa.CheckConstraint("source_count >= 0", name="ck_seo_pages_source_count"),
        sa.CheckConstraint(
            "status NOT IN ('pending_approval', 'published') OR source_count > 0",
            name="ck_seo_pages_sources_required",
        ),
        sa.CheckConstraint(
            "status <> 'published' OR fact_check_at IS NOT NULL",
            name="ck_seo_pages_fact_checked",
        ),
        sa.CheckConstraint(
            "kind NOT IN ('visa', 'legal') OR staff_verified_at IS NOT NULL "
            "OR status <> 'published'",
            name="ck_seo_pages_staff_verified",
        ),
        sa.CheckConstraint("review_interval_days >= 1", name="ck_seo_pages_review_interval"),
        sa.CheckConstraint(
            "quality_threshold_bps BETWEEN 1 AND 10000", name="ck_seo_pages_threshold"
        ),
        sa.PrimaryKeyConstraint("id", name="op_pk_seo_pages"),
        sa.UniqueConstraint("tenant_id", "slug", name="uq_seo_pages_tenant_slug"),
    )
    for name, columns in (
        ("ix_seo_pages_tenant_status", ["tenant_id", "status"]),
        ("ix_seo_pages_tenant_kind", ["tenant_id", "kind"]),
        ("ix_seo_pages_review_due", ["tenant_id", "next_review_at"]),
    ):
        op.create_index(name, "seo_pages", columns)

    op.create_table(
        "seo_sources",
        *_audit_columns(),
        sa.Column(
            "page_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("seo_pages.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("ref", sa.String(500), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column(
            "verified_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(f"kind IN ({_SOURCE_KINDS})", name="ck_seo_sources_kind"),
        sa.PrimaryKeyConstraint("id", name="op_pk_seo_sources"),
        sa.UniqueConstraint("tenant_id", "page_id", "ref", name="uq_seo_sources_page_ref"),
    )
    op.create_index("ix_seo_sources_page", "seo_sources", ["page_id"])


def downgrade() -> None:
    op.drop_index("ix_seo_sources_page", table_name="seo_sources")
    op.drop_table("seo_sources")
    for name in (
        "ix_seo_pages_review_due",
        "ix_seo_pages_tenant_kind",
        "ix_seo_pages_tenant_status",
    ):
        op.drop_index(name, table_name="seo_pages")
    op.drop_table("seo_pages")
    op.drop_constraint("ck_content_ideas_source", "content_ideas", type_="check")
    op.create_check_constraint(
        "ck_content_ideas_source", "content_ideas", f"source_type IN ({_OLD_SOURCES})"
    )
