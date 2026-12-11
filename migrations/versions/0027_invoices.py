"""add invoices with immutability after issue

Revision ID: 0027
Revises: 0026

An invoice becomes immutable once issued or voided. Drafts may be updated until
then; the trigger enforces the same rule as the ORM for raw SQL writers.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0027"
down_revision: str | None = "0026"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TENANT_DEFAULT = sa.text("'00000000-0000-0000-0000-000000000001'::uuid")
_CURRENCY = "'^[A-Z]{3}$'"
_KINDS = "'proforma', 'tax', 'receipt', 'credit_note', 'voucher'"
_STATUSES = "'draft', 'pending_accountant', 'issued', 'void'"


def upgrade() -> None:
    op.execute(
        """
        CREATE FUNCTION billing_block_issued_mutation() RETURNS trigger AS $$
        BEGIN
          IF OLD.status = 'void' OR (OLD.status = 'issued' AND NEW.status <> 'void') THEN
            RAISE EXCEPTION 'issued invoices are immutable';
          END IF;
          IF TG_OP = 'DELETE' THEN
            RETURN OLD;
          END IF;
          RETURN NEW;
        END;
        $$ LANGUAGE plpgsql
        """
    )
    op.create_table(
        "invoices",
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
        sa.Column("series", sa.String(length=40), nullable=False),
        sa.Column("financial_year", sa.String(length=7), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="draft"),
        sa.Column("total_paise", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.CHAR(length=3), nullable=False),
        sa.Column("lines", postgresql.JSONB(), nullable=False),
        sa.Column("pdf_ref", sa.String(length=500), nullable=True),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("accountant_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("void_reason", sa.String(length=80), nullable=True),
        sa.Column("source_calculation_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.CheckConstraint(f"kind IN ({_KINDS})", name="ck_invoices_kind"),
        sa.CheckConstraint(f"status IN ({_STATUSES})", name="ck_invoices_status"),
        sa.CheckConstraint("number >= 1", name="ck_invoices_number_positive"),
        sa.CheckConstraint("total_paise >= 0", name="ck_invoices_total_non_negative"),
        sa.CheckConstraint(f"currency ~ {_CURRENCY}", name="ck_invoices_currency"),
        sa.CheckConstraint(
            "status <> 'issued' OR (issued_at IS NOT NULL AND accountant_id IS NOT NULL)",
            name="ck_invoices_issued_by_accountant",
        ),
        sa.PrimaryKeyConstraint("id", name="op_pk_invoices"),
        sa.UniqueConstraint(
            "tenant_id", "series", "financial_year", "number", name="uq_invoices_number"
        ),
    )
    op.create_index("ix_invoices_tenant_booking", "invoices", ["tenant_id", "booking_id"])
    op.execute(
        """
        CREATE TRIGGER invoices_block_issued_mutation
        BEFORE UPDATE OR DELETE ON invoices
        FOR EACH ROW EXECUTE FUNCTION billing_block_issued_mutation()
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS invoices_block_issued_mutation ON invoices")
    op.drop_index("ix_invoices_tenant_booking", table_name="invoices")
    op.drop_table("invoices")
    op.execute("DROP FUNCTION IF EXISTS billing_block_issued_mutation()")
