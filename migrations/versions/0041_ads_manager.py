"""add ads campaigns, caps and human budget changes

Revision ID: 0041
Revises: 0040

Spend caps are integer paise with a currency code. Budget increases are A0,
owner-only actions recorded by a human; the system never performs them.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0041"
down_revision: str | None = "0040"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TENANT_DEFAULT = sa.text("'00000000-0000-0000-0000-000000000001'::uuid")
_PLATFORMS = "'google', 'meta'"
_STATUSES = "'draft', 'pending_approval', 'approved', 'active', 'paused', 'rejected'"
_KINDS = "'text', 'image_ref'"
_CHANGE_STATUSES = "'pending', 'applied'"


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
        "ad_campaigns",
        *_common(),
        sa.Column("platform", sa.String(20), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("objective", sa.String(80), nullable=False),
        sa.Column("status", sa.String(20), server_default="draft", nullable=False),
        sa.Column("daily_cap_paise", sa.BigInteger(), nullable=False),
        sa.Column("monthly_cap_paise", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.CHAR(3), nullable=False),
        sa.Column(
            "approval_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("approval_requests.id", ondelete="SET NULL"),
            nullable=True,
            unique=True,
        ),
        sa.Column("external_ref", sa.String(200), nullable=True),
        _user_fk("created_by"),
        sa.CheckConstraint(f"platform IN ({_PLATFORMS})", name="ck_ad_campaigns_platform"),
        sa.CheckConstraint(f"status IN ({_STATUSES})", name="ck_ad_campaigns_status"),
        sa.CheckConstraint("daily_cap_paise > 0", name="ck_ad_campaigns_daily_cap"),
        sa.CheckConstraint("monthly_cap_paise > 0", name="ck_ad_campaigns_monthly_cap"),
        sa.CheckConstraint(
            "monthly_cap_paise >= daily_cap_paise", name="ck_ad_campaigns_monthly_covers_daily"
        ),
        sa.CheckConstraint("length(currency) = 3", name="ck_ad_campaigns_currency"),
        sa.PrimaryKeyConstraint("id", name="op_pk_ad_campaigns"),
        sa.UniqueConstraint("tenant_id", "platform", "name", name="uq_ad_campaigns_name"),
    )
    op.create_index("ix_ad_campaigns_tenant_status", "ad_campaigns", ["tenant_id", "status"])

    op.create_table(
        "ad_creatives",
        *_common(),
        sa.Column(
            "campaign_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("ad_campaigns.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("copy", sa.Text(), nullable=True),
        sa.Column("asset_ref", sa.String(500), nullable=True),
        _user_fk("created_by"),
        sa.CheckConstraint(f"kind IN ({_KINDS})", name="ck_ad_creatives_kind"),
        sa.CheckConstraint(
            "kind <> 'text' OR length(btrim(copy)) > 0", name="ck_ad_creatives_text"
        ),
        sa.CheckConstraint(
            "kind <> 'image_ref' OR length(btrim(asset_ref)) > 0", name="ck_ad_creatives_asset"
        ),
        sa.PrimaryKeyConstraint("id", name="op_pk_ad_creatives"),
    )
    op.create_index("ix_ad_creatives_campaign", "ad_creatives", ["campaign_id"])

    op.create_table(
        "ad_spend",
        *_common(),
        sa.Column(
            "campaign_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("ad_campaigns.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("amount_paise", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.CHAR(3), nullable=False),
        sa.Column("external_ref", sa.String(200), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("amount_paise >= 0", name="ck_ad_spend_amount"),
        sa.CheckConstraint("length(currency) = 3", name="ck_ad_spend_currency"),
        sa.PrimaryKeyConstraint("id", name="op_pk_ad_spend"),
        sa.UniqueConstraint("tenant_id", "campaign_id", "external_ref", name="uq_ad_spend_ref"),
    )
    op.create_index("ix_ad_spend_campaign_occurred", "ad_spend", ["campaign_id", "occurred_at"])

    op.create_table(
        "ad_budget_changes",
        *_common(),
        sa.Column(
            "campaign_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("ad_campaigns.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("previous_paise", sa.BigInteger(), nullable=False),
        sa.Column("proposed_paise", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.CHAR(3), nullable=False),
        sa.Column("status", sa.String(20), server_default="pending", nullable=False),
        _user_fk("requested_by"),
        _user_fk("owner_id"),
        sa.Column("owner_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "recorded_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(f"status IN ({_CHANGE_STATUSES})", name="ck_ad_budget_changes_status"),
        sa.CheckConstraint("proposed_paise > previous_paise", name="ck_ad_budget_changes_increase"),
        sa.CheckConstraint(
            "status <> 'applied' OR (owner_id IS NOT NULL AND owner_at IS NOT NULL)",
            name="ck_ad_budget_changes_owner",
        ),
        sa.CheckConstraint("length(currency) = 3", name="ck_ad_budget_changes_currency"),
        sa.PrimaryKeyConstraint("id", name="op_pk_ad_budget_changes"),
    )
    op.create_index("ix_ad_budget_changes_campaign", "ad_budget_changes", ["campaign_id", "status"])


def downgrade() -> None:
    for name, table in (
        ("ix_ad_budget_changes_campaign", "ad_budget_changes"),
        ("ix_ad_spend_campaign_occurred", "ad_spend"),
        ("ix_ad_creatives_campaign", "ad_creatives"),
        ("ix_ad_campaigns_tenant_status", "ad_campaigns"),
    ):
        op.drop_index(name, table_name=table)
    for table in ("ad_budget_changes", "ad_spend", "ad_creatives", "ad_campaigns"):
        op.drop_table(table)
