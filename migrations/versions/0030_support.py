"""add approved KB articles and support requests

Revision ID: 0030
Revises: 0029

KB rows are synthetic fixtures until the owner supplies approved content. A
support request records a human task only; it never executes a change,
cancellation or refund.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0030"
down_revision: str | None = "0029"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TENANT_DEFAULT = sa.text("'00000000-0000-0000-0000-000000000001'::uuid")
_INTENTS = "'status', 'baggage', 'check_in', 'documents', 'change', 'cancel', 'refund', 'visa'"
_KINDS = "'change', 'cancel', 'refund'"
_STATUSES = "'requested', 'awaiting_human'"


def upgrade() -> None:
    op.create_table(
        "kb_articles",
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
        sa.Column("intent", sa.String(40), nullable=False),
        sa.Column("question_key", sa.String(120), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("source_ref", sa.String(200), nullable=False),
        sa.Column("approved_by", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.CheckConstraint(f"intent IN ({_INTENTS})", name="ck_kb_articles_intent"),
        sa.CheckConstraint("length(btrim(body)) > 0", name="ck_kb_articles_body"),
        sa.CheckConstraint("version >= 1", name="ck_kb_articles_version"),
        sa.PrimaryKeyConstraint("id", name="op_pk_kb_articles"),
        sa.UniqueConstraint(
            "tenant_id", "intent", "question_key", "version", name="uq_kb_articles_version"
        ),
    )
    op.create_index(
        "ix_kb_articles_tenant_intent", "kb_articles", ["tenant_id", "intent", "active"]
    )

    op.create_table(
        "support_requests",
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
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="requested"),
        sa.Column("charge_paise", sa.BigInteger(), nullable=True),
        sa.Column("currency", sa.CHAR(length=3), nullable=True),
        sa.Column("reason_code", sa.String(80), nullable=False),
        sa.Column("requested_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("approval_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.CheckConstraint(f"kind IN ({_KINDS})", name="ck_support_requests_kind"),
        sa.CheckConstraint(f"status IN ({_STATUSES})", name="ck_support_requests_status"),
        sa.CheckConstraint(
            "charge_paise IS NULL OR charge_paise >= 0", name="ck_support_requests_charge"
        ),
        sa.PrimaryKeyConstraint("id", name="op_pk_support_requests"),
    )
    op.create_index(
        "ix_support_requests_tenant_booking", "support_requests", ["tenant_id", "booking_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_support_requests_tenant_booking", table_name="support_requests")
    op.drop_table("support_requests")
    op.drop_index("ix_kb_articles_tenant_intent", table_name="kb_articles")
    op.drop_table("kb_articles")
