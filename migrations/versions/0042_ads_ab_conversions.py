"""add ads A/B tests and offline conversions

Revision ID: 0042
Revises: 0041

Variant assignment and conversion attribution keys are deterministic SHA-256
values. Uploads go only through the mock adapter; no ad platform is contacted.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0042"
down_revision: str | None = "0041"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TENANT_DEFAULT = sa.text("'00000000-0000-0000-0000-000000000001'::uuid")


def _common() -> list[sa.Column]:
    return [
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            server_default=_TENANT_DEFAULT,
            nullable=False,
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    ]


def _user_fk(name: str) -> sa.Column:
    return sa.Column(
        name,
        postgresql.UUID(as_uuid=True),
        sa.ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )


def upgrade() -> None:
    op.create_table(
        "ad_ab_tests",
        *_common(),
        sa.Column(
            "campaign_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("ad_campaigns.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column(
            "variants",
            postgresql.JSONB(),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("status", sa.String(20), server_default="draft", nullable=False),
        sa.Column(
            "approval_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("approval_requests.id", ondelete="SET NULL"),
            nullable=True,
            unique=True,
        ),
        _user_fk("created_by"),
        sa.CheckConstraint(
            "status IN ('draft', 'pending_approval', 'running', 'stopped')",
            name="ck_ad_ab_tests_status",
        ),
        sa.CheckConstraint("jsonb_array_length(variants) >= 2", name="ck_ad_ab_tests_variants"),
        sa.PrimaryKeyConstraint("id", name="op_pk_ad_ab_tests"),
        sa.UniqueConstraint("tenant_id", "campaign_id", "name", name="uq_ad_ab_tests_name"),
    )
    op.create_index("ix_ad_ab_tests_campaign", "ad_ab_tests", ["campaign_id", "status"])

    op.create_table(
        "ad_conversions",
        *_common(),
        sa.Column(
            "campaign_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("ad_campaigns.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "booking_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("bookings.id", ondelete="SET NULL"),
            nullable=False,
        ),
        sa.Column("value_paise", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.CHAR(3), nullable=False),
        sa.Column("attribution_key", sa.String(64), nullable=False),
        sa.Column("status", sa.String(20), server_default="pending", nullable=False),
        sa.Column("external_ref", sa.String(200), nullable=True),
        sa.Column("uploaded_at", sa.DateTime(timezone=True), nullable=True),
        _user_fk("created_by"),
        sa.CheckConstraint("status IN ('pending', 'uploaded')", name="ck_ad_conversions_status"),
        sa.CheckConstraint("value_paise >= 0", name="ck_ad_conversions_value"),
        sa.CheckConstraint("length(currency) = 3", name="ck_ad_conversions_currency"),
        sa.CheckConstraint(
            "status <> 'uploaded' OR (external_ref IS NOT NULL AND uploaded_at IS NOT NULL)",
            name="ck_ad_conversions_upload",
        ),
        sa.PrimaryKeyConstraint("id", name="op_pk_ad_conversions"),
        sa.UniqueConstraint("tenant_id", "booking_id", name="uq_ad_conversions_booking"),
    )
    op.create_index(
        "ix_ad_conversions_campaign_status", "ad_conversions", ["campaign_id", "status"]
    )


def downgrade() -> None:
    op.drop_index("ix_ad_conversions_campaign_status", table_name="ad_conversions")
    op.drop_index("ix_ad_ab_tests_campaign", table_name="ad_ab_tests")
    op.drop_table("ad_conversions")
    op.drop_table("ad_ab_tests")
