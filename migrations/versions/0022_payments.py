"""add payment schedules, mock links and recorded gateway events

Revision ID: 0022
Revises: 0021

Mock-only foundation for task 019a. Hosted links carry an obviously fake
``.invalid`` URL and no money moves. No card, PAN, CVV or bank fields exist in
these tables; webhook payloads are reduced to an allow-list before storage.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0022"
down_revision: str | None = "0021"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TENANT_DEFAULT = sa.text("'00000000-0000-0000-0000-000000000001'::uuid")
_CURRENCY = "'^[A-Z]{3}$'"
_SCHEDULE_STATES = "'draft', 'link_requested', 'active', 'cancelled'"
_LINK_STATES = "'pending_approval', 'created', 'paid', 'failed', 'refunded', 'expired'"
_EVENT_DECISIONS = "'applied', 'duplicate', 'late'"


def upgrade() -> None:
    op.create_table(
        "payment_schedules",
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
            "quote_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("quotes.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("currency", sa.CHAR(length=3), nullable=False),
        sa.Column("total_paise", sa.BigInteger(), nullable=False),
        sa.Column("items", postgresql.JSONB(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="draft"),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.CheckConstraint("total_paise >= 0", name="ck_payment_schedules_total_non_negative"),
        sa.CheckConstraint(f"currency ~ {_CURRENCY}", name="ck_payment_schedules_currency"),
        sa.CheckConstraint(f"status IN ({_SCHEDULE_STATES})", name="ck_payment_schedules_status"),
        sa.CheckConstraint(
            "jsonb_typeof(items) = 'array'", name="ck_payment_schedules_items_array"
        ),
        sa.PrimaryKeyConstraint("id", name="op_pk_payment_schedules"),
    )
    op.create_index(
        "ix_payment_schedules_tenant_quote", "payment_schedules", ["tenant_id", "quote_id"]
    )

    op.create_table(
        "payment_links",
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
            "schedule_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("payment_schedules.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "approval_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("approval_requests.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("gateway_ref", sa.String(length=120), nullable=False),
        sa.Column(
            "status", sa.String(length=20), nullable=False, server_default="pending_approval"
        ),
        sa.Column("url", sa.Text(), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(f"status IN ({_LINK_STATES})", name="ck_payment_links_status"),
        sa.PrimaryKeyConstraint("id", name="op_pk_payment_links"),
        sa.UniqueConstraint("tenant_id", "gateway_ref", name="uq_payment_links_tenant_gateway_ref"),
    )
    op.create_index(
        "ix_payment_links_tenant_schedule", "payment_links", ["tenant_id", "schedule_id"]
    )

    op.create_table(
        "payment_events",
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
        sa.Column("event_id", sa.String(length=200), nullable=False),
        sa.Column("status", sa.String(length=40), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("payload_hash", sa.CHAR(length=64), nullable=False),
        sa.Column("decision", sa.String(length=20), nullable=False),
        sa.CheckConstraint(f"decision IN ({_EVENT_DECISIONS})", name="ck_payment_events_decision"),
        sa.PrimaryKeyConstraint("id", name="op_pk_payment_events"),
        sa.UniqueConstraint("tenant_id", "event_id", name="uq_payment_events_tenant_event_id"),
    )
    op.create_index("ix_payment_events_link_occurred", "payment_events", ["link_id", "occurred_at"])


def downgrade() -> None:
    op.drop_index("ix_payment_events_link_occurred", table_name="payment_events")
    op.drop_table("payment_events")
    op.drop_index("ix_payment_links_tenant_schedule", table_name="payment_links")
    op.drop_table("payment_links")
    op.drop_index("ix_payment_schedules_tenant_quote", table_name="payment_schedules")
    op.drop_table("payment_schedules")
