"""add invoice series and append-only ledger entries

Revision ID: 0026
Revises: 0025

Mock-only billing foundation. Numbering is allocated with a row lock so a
concurrent call cannot skip or duplicate a number. Ledger rows are append-only:
no update or delete is permitted, including by ORM code.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0026"
down_revision: str | None = "0025"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TENANT_DEFAULT = sa.text("'00000000-0000-0000-0000-000000000001'::uuid")
_CURRENCY = "'^[A-Z]{3}$'"
_KINDS = "'customer_receipt', 'supplier_cost', 'margin', 'tax', 'credit'"

_FY_PATTERN = "'^[0-9]{4}-[0-9]{2}$'"


def _append_only(table: str) -> None:
    op.execute(
        f"""
        CREATE TRIGGER {table}_block_mutation
        BEFORE UPDATE OR DELETE ON {table}
        FOR EACH ROW EXECUTE FUNCTION travelos_block_append_only()
        """
    )
    op.execute(
        f"""
        CREATE TRIGGER {table}_block_truncate
        BEFORE TRUNCATE ON {table}
        FOR EACH STATEMENT EXECUTE FUNCTION travelos_block_append_only()
        """
    )


def _drop_append_only(table: str) -> None:
    op.execute(f"DROP TRIGGER IF EXISTS {table}_block_truncate ON {table}")
    op.execute(f"DROP TRIGGER IF EXISTS {table}_block_mutation ON {table}")


def upgrade() -> None:
    op.create_table(
        "invoice_series",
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
        sa.Column("series", sa.String(length=40), nullable=False),
        sa.Column("financial_year", sa.String(length=7), nullable=False),
        sa.Column("last_number", sa.Integer(), nullable=False, server_default="0"),
        sa.CheckConstraint("length(btrim(series)) > 0", name="ck_invoice_series_series"),
        sa.CheckConstraint(
            f"financial_year ~ {_FY_PATTERN}", name="ck_invoice_series_financial_year"
        ),
        sa.CheckConstraint("last_number >= 0", name="ck_invoice_series_last_non_negative"),
        sa.PrimaryKeyConstraint("id", name="op_pk_invoice_series"),
        sa.UniqueConstraint(
            "tenant_id", "series", "financial_year", name="uq_invoice_series_tenant_series_fy"
        ),
    )

    op.create_table(
        "ledger_entries",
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
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("amount_paise", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.CHAR(length=3), nullable=False),
        sa.Column("source_type", sa.String(length=40), nullable=False),
        sa.Column("source_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.CheckConstraint(f"kind IN ({_KINDS})", name="ck_ledger_entries_kind"),
        sa.CheckConstraint("amount_paise >= 0", name="ck_ledger_entries_amount_non_negative"),
        sa.CheckConstraint(f"currency ~ {_CURRENCY}", name="ck_ledger_entries_currency"),
        sa.PrimaryKeyConstraint("id", name="op_pk_ledger_entries"),
    )
    op.create_index(
        "ix_ledger_entries_tenant_booking", "ledger_entries", ["tenant_id", "booking_id"]
    )
    _append_only("ledger_entries")


def downgrade() -> None:
    _drop_append_only("ledger_entries")
    op.drop_index("ix_ledger_entries_tenant_booking", table_name="ledger_entries")
    op.drop_table("ledger_entries")
    op.drop_table("invoice_series")
