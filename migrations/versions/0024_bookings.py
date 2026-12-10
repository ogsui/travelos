"""add booking records and idempotent supplier attempts

Revision ID: 0024
Revises: 0023

The booking orchestrator never moves money and never contacts a real supplier
in test mode. ``booking_attempts`` records one result per operation key so a
retried worker cannot call hold or ticket twice.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0024"
down_revision: str | None = "0023"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TENANT_DEFAULT = sa.text("'00000000-0000-0000-0000-000000000001'::uuid")
_CURRENCY = "'^[A-Z]{3}$'"
_STATES = (
    "'PENDING_CONFIRMATION', 'REVALIDATING', 'HELD', 'TICKETING', "
    "'CONFIRMED', 'FAILED_PARTIAL', 'NEEDS_HUMAN', 'CANCEL_REQUESTED', 'CANCELLED'"
)
_OPERATIONS = "'hold', 'ticket'"


def upgrade() -> None:
    op.create_table(
        "bookings",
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
        sa.Column("revision_number", sa.Integer(), nullable=False),
        sa.Column("supplier", sa.String(length=120), nullable=False),
        sa.Column("offer_id", sa.String(length=200), nullable=False),
        sa.Column("traveller_count", sa.Integer(), nullable=False),
        sa.Column("total_paise", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.CHAR(length=3), nullable=False),
        sa.Column(
            "state", sa.String(length=24), nullable=False, server_default="PENDING_CONFIRMATION"
        ),
        sa.Column("hold_ref", sa.String(length=200), nullable=True),
        sa.Column("hold_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("booking_ref", sa.String(length=200), nullable=True),
        sa.Column("confirmed_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("revision_number >= 1", name="ck_bookings_revision_positive"),
        sa.CheckConstraint("traveller_count >= 1", name="ck_bookings_travellers_positive"),
        sa.CheckConstraint("total_paise >= 0", name="ck_bookings_total_non_negative"),
        sa.CheckConstraint(f"currency ~ {_CURRENCY}", name="ck_bookings_currency"),
        sa.CheckConstraint(f"state IN ({_STATES})", name="ck_bookings_state"),
        sa.CheckConstraint(
            "confirmed_at IS NULL OR confirmed_by IS NOT NULL",
            name="ck_bookings_confirmation_has_human",
        ),
        sa.PrimaryKeyConstraint("id", name="op_pk_bookings"),
    )
    op.create_index("ix_bookings_tenant_quote", "bookings", ["tenant_id", "quote_id"])
    op.create_index("ix_bookings_tenant_state", "bookings", ["tenant_id", "state"])

    op.create_table(
        "booking_attempts",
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
            "booking_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("bookings.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("operation", sa.String(length=20), nullable=False),
        sa.Column("key", sa.String(length=200), nullable=False),
        sa.Column("result", postgresql.JSONB(), nullable=False),
        sa.CheckConstraint(f"operation IN ({_OPERATIONS})", name="ck_booking_attempts_operation"),
        sa.PrimaryKeyConstraint("id", name="op_pk_booking_attempts"),
        sa.UniqueConstraint(
            "tenant_id", "operation", "key", name="uq_booking_attempts_tenant_op_key"
        ),
    )
    op.create_index(
        "ix_booking_attempts_tenant_booking", "booking_attempts", ["tenant_id", "booking_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_booking_attempts_tenant_booking", table_name="booking_attempts")
    op.drop_table("booking_attempts")
    op.drop_index("ix_bookings_tenant_state", table_name="bookings")
    op.drop_index("ix_bookings_tenant_quote", table_name="bookings")
    op.drop_table("bookings")
