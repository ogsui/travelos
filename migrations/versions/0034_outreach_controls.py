"""add outreach kill switches

Revision ID: 0034
Revises: 0033

One control row per tenant. Cold outreach is LOCKED OFF at the database level:
enabling it requires an owner decision and a recorded legal basis, which cannot
be satisfied by a dashboard toggle or a service call.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0034"
down_revision: str | None = "0033"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TENANT_DEFAULT = sa.text("'00000000-0000-0000-0000-000000000001'::uuid")


def upgrade() -> None:
    op.create_table(
        "outreach_controls",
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
        sa.Column("global_stop", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("global_stop_reason", sa.String(120), nullable=True),
        sa.Column("cold_outreach_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("updated_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.CheckConstraint(
            "cold_outreach_enabled = false", name="ck_outreach_cold_outreach_locked_off"
        ),
        sa.PrimaryKeyConstraint("id", name="op_pk_outreach_controls"),
        sa.UniqueConstraint("tenant_id", name="uq_outreach_controls_tenant"),
    )


def downgrade() -> None:
    op.drop_table("outreach_controls")
