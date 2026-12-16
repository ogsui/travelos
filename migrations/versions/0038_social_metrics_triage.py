"""add social metrics, inbox triage and gated replies

Revision ID: 0038
Revises: 0037

Message bodies are untrusted customer text and are stored encrypted. Metrics are
read-only counts. A reply is only ever a draft behind an approval; nothing is
sent from this module.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0038"
down_revision: str | None = "0037"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TENANT_DEFAULT = sa.text("'00000000-0000-0000-0000-000000000001'::uuid")
_METRICS = "'impressions', 'reach', 'likes', 'comments', 'shares', 'clicks'"
_INBOX_KINDS = "'comment', 'direct_message'"
_INBOX_STATUSES = "'new', 'triaged', 'replied', 'ignored'"
_CATEGORIES = "'thanks', 'faq', 'complaint', 'other'"
_REPLY_STATUSES = "'pending_approval', 'approved', 'rejected'"


def upgrade() -> None:
    op.create_table(
        "social_metric_samples",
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
            "account_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("social_accounts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "scheduled_post_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("scheduled_posts.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("metric", sa.String(40), nullable=False),
        sa.Column("value", sa.BigInteger(), nullable=False),
        sa.Column("captured_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("source", sa.String(40), nullable=False, server_default="mock"),
        sa.Column("idempotency_key", sa.String(200), nullable=False),
        sa.CheckConstraint(f"metric IN ({_METRICS})", name="ck_social_metric_samples_metric"),
        sa.CheckConstraint("value >= 0", name="ck_social_metric_samples_value"),
        sa.PrimaryKeyConstraint("id", name="op_pk_social_metric_samples"),
        sa.UniqueConstraint(
            "tenant_id", "account_id", "idempotency_key", name="uq_social_metric_samples_key"
        ),
    )
    op.create_index(
        "ix_social_metric_samples_account",
        "social_metric_samples",
        ["tenant_id", "account_id", "captured_at"],
    )

    op.create_table(
        "social_inbox_items",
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
            "account_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("social_accounts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("external_ref", sa.String(200), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="triaged"),
        sa.Column("category", sa.String(20), nullable=True),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.CheckConstraint(f"kind IN ({_INBOX_KINDS})", name="ck_social_inbox_items_kind"),
        sa.CheckConstraint(f"status IN ({_INBOX_STATUSES})", name="ck_social_inbox_items_status"),
        sa.CheckConstraint(
            f"category IS NULL OR category IN ({_CATEGORIES})",
            name="ck_social_inbox_items_category",
        ),
        sa.PrimaryKeyConstraint("id", name="op_pk_social_inbox_items"),
        sa.UniqueConstraint(
            "tenant_id", "account_id", "external_ref", name="uq_social_inbox_items_ref"
        ),
    )
    op.create_index("ix_social_inbox_items_status", "social_inbox_items", ["tenant_id", "status"])

    op.create_table(
        "social_replies",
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
            "inbox_item_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("social_inbox_items.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "account_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("social_accounts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="pending_approval"),
        sa.Column(
            "approval_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("approval_requests.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.CheckConstraint(f"status IN ({_REPLY_STATUSES})", name="ck_social_replies_status"),
        sa.PrimaryKeyConstraint("id", name="op_pk_social_replies"),
    )
    op.create_index("ix_social_replies_item", "social_replies", ["tenant_id", "inbox_item_id"])


def downgrade() -> None:
    op.drop_index("ix_social_replies_item", table_name="social_replies")
    op.drop_table("social_replies")
    op.drop_index("ix_social_inbox_items_status", table_name="social_inbox_items")
    op.drop_table("social_inbox_items")
    op.drop_index("ix_social_metric_samples_account", table_name="social_metric_samples")
    op.drop_table("social_metric_samples")
