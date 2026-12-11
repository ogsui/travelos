"""add booking references and human-recorded supplier payments

Revision ID: 0025
Revises: 0024

Ticket/voucher references are internal strings supplied by a human, never
supplier-generated data invented by the system. Supplier payments are records
of money a human paid outside TravelOS; the system never moves money.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0025"
down_revision: str | None = "0024"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TENANT_DEFAULT = sa.text("'00000000-0000-0000-0000-000000000001'::uuid")
_CURRENCY = "'^[A-Z]{3}$'"


def upgrade() -> None:
    op.add_column("bookings", sa.Column("ticket_ref", sa.String(length=200), nullable=True))
    op.add_column("bookings", sa.Column("voucher_ref", sa.String(length=200), nullable=True))

    op.create_table(
        "supplier_payments",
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
        sa.Column("supplier", sa.String(length=120), nullable=False),
        sa.Column("amount_paise", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.CHAR(length=3), nullable=False),
        sa.Column("reference", sa.String(length=200), nullable=False),
        sa.Column("recorded_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.CheckConstraint("amount_paise > 0", name="ck_supplier_payments_amount_positive"),
        sa.CheckConstraint(f"currency ~ {_CURRENCY}", name="ck_supplier_payments_currency"),
        sa.CheckConstraint("length(btrim(reference)) > 0", name="ck_supplier_payments_reference"),
        sa.PrimaryKeyConstraint("id", name="op_pk_supplier_payments"),
    )
    op.create_index(
        "ix_supplier_payments_tenant_booking", "supplier_payments", ["tenant_id", "booking_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_supplier_payments_tenant_booking", table_name="supplier_payments")
    op.drop_table("supplier_payments")
    op.drop_column("bookings", "voucher_ref")
    op.drop_column("bookings", "ticket_ref")
