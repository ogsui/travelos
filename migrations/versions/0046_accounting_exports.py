"""add accounting export records

Revision ID: 0046
Revises: 0045

Exports are idempotent per tenant/kind/key. No real workbook, Tally or Zoho
format is implemented until the owner supplies layouts and accountant sign-off.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0046"
down_revision: str | None = "0045"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TENANT_DEFAULT = sa.text("'00000000-0000-0000-0000-000000000001'::uuid")
_KINDS = "'invoice_update', 'monthly_pack', 'tally', 'zoho', 'reconciliation'"


def upgrade() -> None:
    op.create_table(
        "accounting_exports",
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
        sa.Column("kind", sa.String(30), nullable=False),
        sa.Column("subject_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("idempotency_key", sa.String(200), nullable=False),
        sa.Column("external_ref", sa.String(300), nullable=False),
        sa.Column("row_count", sa.Integer(), nullable=False),
        sa.Column(
            "created_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.CheckConstraint(f"kind IN ({_KINDS})", name="ck_accounting_exports_kind"),
        sa.CheckConstraint("row_count >= 0", name="ck_accounting_exports_row_count"),
        sa.PrimaryKeyConstraint("id", name="op_pk_accounting_exports"),
        sa.UniqueConstraint(
            "tenant_id", "kind", "idempotency_key", name="uq_accounting_exports_key"
        ),
    )


def downgrade() -> None:
    op.drop_table("accounting_exports")
