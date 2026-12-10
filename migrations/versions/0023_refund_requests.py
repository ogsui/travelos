"""add refund requests

Revision ID: 0023
Revises: 0022

A refund request is a record only. The system never moves money: a human marks
it executed after the gateway refund has been performed outside TravelOS.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0023"
down_revision: str | None = "0022"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TENANT_DEFAULT = sa.text("'00000000-0000-0000-0000-000000000001'::uuid")
_REASONS = "'customer_request', 'duplicate_charge', 'cancelled_trip'"


def upgrade() -> None:
    op.create_table(
        "refund_requests",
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
            "link_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("payment_links.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("amount_paise", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.CHAR(length=3), nullable=False),
        sa.Column("reason_code", sa.String(length=40), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="requested"),
        sa.Column("requested_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("executed_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("executed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("amount_paise > 0", name="ck_refund_requests_amount_positive"),
        sa.CheckConstraint("currency ~ '^[A-Z]{3}$'", name="ck_refund_requests_currency"),
        sa.CheckConstraint(f"reason_code IN ({_REASONS})", name="ck_refund_requests_reason_code"),
        sa.CheckConstraint("status IN ('requested', 'executed')", name="ck_refund_requests_status"),
        sa.CheckConstraint(
            "status <> 'executed' OR (executed_by IS NOT NULL AND executed_at IS NOT NULL)",
            name="ck_refund_requests_executed_by_human",
        ),
        sa.PrimaryKeyConstraint("id", name="op_pk_refund_requests"),
    )
    op.create_index("ix_refund_requests_tenant_status", "refund_requests", ["tenant_id", "status"])


def downgrade() -> None:
    op.drop_index("ix_refund_requests_tenant_status", table_name="refund_requests")
    op.drop_table("refund_requests")
