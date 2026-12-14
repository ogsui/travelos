"""add feedback, testimonials, referrals and reward ledger

Revision ID: 0032
Revises: 0031

A testimonial cannot exist without a consent reference (DB constraint). Reward
rows are records behind approval; no payout or outbound message is performed.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0032"
down_revision: str | None = "0031"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TENANT_DEFAULT = sa.text("'00000000-0000-0000-0000-000000000001'::uuid")
_CURRENCY = "'^[A-Z]{3}$'"
_CHANNELS = "'whatsapp', 'email', 'sms', 'phone', 'web_form'"
_TSTATES = "'draft', 'pending_approval', 'approved', 'published'"
_RSTATES = "'requested', 'approved'"


def upgrade() -> None:
    op.create_table(
        "feedback_requests",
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
        sa.Column("channel", sa.String(20), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
        sa.Column("requested_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("approval_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.CheckConstraint(f"channel IN ({_CHANNELS})", name="ck_feedback_requests_channel"),
        sa.PrimaryKeyConstraint("id", name="op_pk_feedback_requests"),
    )

    op.create_table(
        "testimonials",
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
        sa.Column("customer_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("consent_ref", sa.String(200), nullable=False),
        sa.Column("approval_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="draft"),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.CheckConstraint(
            "length(btrim(consent_ref)) > 0", name="ck_testimonials_consent_required"
        ),
        sa.CheckConstraint("length(btrim(body)) > 0", name="ck_testimonials_body"),
        sa.CheckConstraint(f"status IN ({_TSTATES})", name="ck_testimonials_status"),
        sa.PrimaryKeyConstraint("id", name="op_pk_testimonials"),
    )

    op.create_table(
        "referral_codes",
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
        sa.Column("customer_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("code", sa.String(40), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="active"),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.CheckConstraint("length(btrim(code)) >= 4", name="ck_referral_codes_code"),
        sa.CheckConstraint("status IN ('active', 'revoked')", name="ck_referral_codes_status"),
        sa.PrimaryKeyConstraint("id", name="op_pk_referral_codes"),
        sa.UniqueConstraint("tenant_id", "code", name="uq_referral_codes_tenant_code"),
    )

    op.create_table(
        "reward_ledger",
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
            "referral_code_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("referral_codes.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("reason_code", sa.String(80), nullable=False),
        sa.Column("amount_paise", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.CHAR(length=3), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="requested"),
        sa.Column("approval_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("requested_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.CheckConstraint("amount_paise > 0", name="ck_reward_ledger_amount"),
        sa.CheckConstraint(f"currency ~ {_CURRENCY}", name="ck_reward_ledger_currency"),
        sa.CheckConstraint(f"status IN ({_RSTATES})", name="ck_reward_ledger_status"),
        sa.PrimaryKeyConstraint("id", name="op_pk_reward_ledger"),
    )


def downgrade() -> None:
    op.drop_table("reward_ledger")
    op.drop_table("referral_codes")
    op.drop_table("testimonials")
    op.drop_table("feedback_requests")
