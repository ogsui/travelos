"""add content ideas, licensed assets and gated drafts

Revision ID: 0035
Revises: 0034

Every price or offer in a draft must cite an unexpired supplier price snapshot.
Assets carry source and licence metadata; AI-generated images are flagged for
labelling. Drafts enter the existing approval matrix and are never published.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0035"
down_revision: str | None = "0034"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TENANT_DEFAULT = sa.text("'00000000-0000-0000-0000-000000000001'::uuid")
_SOURCES = "'offer', 'festival', 'seasonality'"
_STATUSES = "'new', 'scheduled', 'rejected'"
_CHANNELS = "'whatsapp', 'email', 'sms', 'instagram', 'facebook', 'google_business', 'web_form'"
_DSTATES = "'draft', 'pending_approval', 'approved'"


def upgrade() -> None:
    op.create_table(
        "content_ideas",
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
        sa.Column("source_type", sa.String(20), nullable=False),
        sa.Column("source_ref", sa.String(200), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("proposed_date", sa.Date(), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="new"),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.CheckConstraint(f"source_type IN ({_SOURCES})", name="ck_content_ideas_source"),
        sa.CheckConstraint("length(btrim(title)) > 0", name="ck_content_ideas_title"),
        sa.CheckConstraint(f"status IN ({_STATUSES})", name="ck_content_ideas_status"),
        sa.PrimaryKeyConstraint("id", name="op_pk_content_ideas"),
    )

    op.create_table(
        "content_assets",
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
        sa.Column("ref", sa.String(500), nullable=False),
        sa.Column("source", sa.String(200), nullable=False),
        sa.Column("licence", sa.String(200), nullable=False),
        sa.Column("licence_expires_at", sa.Date(), nullable=True),
        sa.Column("ai_generated", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.CheckConstraint("length(btrim(licence)) > 0", name="ck_content_assets_licence"),
        sa.PrimaryKeyConstraint("id", name="op_pk_content_assets"),
    )

    op.create_table(
        "content_drafts",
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
        sa.Column(
            "idea_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("content_ideas.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("channel", sa.String(20), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column(
            "asset_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("content_assets.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("price_snapshot_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("price_claim_paise", sa.BigInteger(), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="draft"),
        sa.Column("approval_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.CheckConstraint(f"channel IN ({_CHANNELS})", name="ck_content_drafts_channel"),
        sa.CheckConstraint("length(btrim(body)) > 0", name="ck_content_drafts_body"),
        sa.CheckConstraint(
            "price_claim_paise IS NULL OR price_snapshot_id IS NOT NULL",
            name="ck_content_drafts_price_citation",
        ),
        sa.CheckConstraint(f"status IN ({_DSTATES})", name="ck_content_drafts_status"),
        sa.PrimaryKeyConstraint("id", name="op_pk_content_drafts"),
    )


def downgrade() -> None:
    op.drop_table("content_drafts")
    op.drop_table("content_assets")
    op.drop_table("content_ideas")
