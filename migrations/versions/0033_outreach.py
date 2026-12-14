"""add campaigns, approved templates and targeted audiences

Revision ID: 0033
Revises: 0032

A campaign cannot send: the new-audience action is LOCKED A1 and only a human
may approve an audience. Templates are synthetic fixtures until the owner
supplies approved provider templates.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0033"
down_revision: str | None = "0032"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TENANT_DEFAULT = sa.text("'00000000-0000-0000-0000-000000000001'::uuid")
_CHANNELS = "'whatsapp', 'email', 'sms', 'phone', 'web_form'"
_STATUSES = "'draft', 'pending_approval', 'approved', 'paused'"
_VARIANTS = "'A', 'B'"
_AUDIENCE_STATES = "'targeted', 'excluded'"


def upgrade() -> None:
    op.create_table(
        "campaigns",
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
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("channel", sa.String(20), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="draft"),
        sa.Column("approval_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.CheckConstraint("length(btrim(name)) > 0", name="ck_campaigns_name"),
        sa.CheckConstraint(f"channel IN ({_CHANNELS})", name="ck_campaigns_channel"),
        sa.CheckConstraint(f"status IN ({_STATUSES})", name="ck_campaigns_status"),
        sa.PrimaryKeyConstraint("id", name="op_pk_campaigns"),
    )

    op.create_table(
        "campaign_templates",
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
            "campaign_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("campaigns.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("variant", sa.CHAR(length=1), nullable=False),
        sa.Column("template_key", sa.String(80), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("approved_by", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(f"variant IN ({_VARIANTS})", name="ck_campaign_templates_variant"),
        sa.CheckConstraint("length(btrim(body)) > 0", name="ck_campaign_templates_body"),
        sa.PrimaryKeyConstraint("id", name="op_pk_campaign_templates"),
        sa.UniqueConstraint(
            "tenant_id", "campaign_id", "variant", name="uq_campaign_templates_variant"
        ),
    )

    op.create_table(
        "campaign_audiences",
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
            "campaign_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("campaigns.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("contact_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("customer_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="targeted"),
        sa.Column("reason_code", sa.String(80), nullable=True),
        sa.CheckConstraint(f"status IN ({_AUDIENCE_STATES})", name="ck_campaign_audiences_status"),
        sa.PrimaryKeyConstraint("id", name="op_pk_campaign_audiences"),
        sa.UniqueConstraint(
            "tenant_id", "campaign_id", "contact_id", name="uq_campaign_audiences_contact"
        ),
    )


def downgrade() -> None:
    op.drop_table("campaign_audiences")
    op.drop_table("campaign_templates")
    op.drop_table("campaigns")
