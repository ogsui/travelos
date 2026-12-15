"""add social accounts and scheduled posts

Revision ID: 0037
Revises: 0036

Only a pointer to an approved secret-store entry is stored, never a token.
Publishing is mock-only; no platform API is contacted.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0037"
down_revision: str | None = "0036"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TENANT_DEFAULT = sa.text("'00000000-0000-0000-0000-000000000001'::uuid")
_PLATFORMS = "'instagram', 'facebook', 'linkedin', 'youtube', 'threads', 'x'"
_STATUSES = "'queued', 'published', 'failed'"


def upgrade() -> None:
    op.create_table(
        "social_accounts",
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
        sa.Column("platform", sa.String(20), nullable=False),
        sa.Column("account_ref", sa.String(200), nullable=False),
        sa.Column("token_ref", sa.String(200), nullable=False),
        sa.Column("token_expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.CheckConstraint(f"platform IN ({_PLATFORMS})", name="ck_social_accounts_platform"),
        sa.CheckConstraint("length(btrim(token_ref)) > 0", name="ck_social_accounts_token_ref"),
        sa.PrimaryKeyConstraint("id", name="op_pk_social_accounts"),
        sa.UniqueConstraint(
            "tenant_id", "platform", "account_ref", name="uq_social_accounts_tenant_account"
        ),
    )

    op.create_table(
        "scheduled_posts",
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
            "draft_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("content_drafts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "account_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("social_accounts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="queued"),
        sa.Column("idempotency_key", sa.String(200), nullable=False),
        sa.Column("publish_ref", sa.String(200), nullable=True),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.CheckConstraint(f"status IN ({_STATUSES})", name="ck_scheduled_posts_status"),
        sa.PrimaryKeyConstraint("id", name="op_pk_scheduled_posts"),
        sa.UniqueConstraint(
            "tenant_id", "account_id", "idempotency_key", name="uq_scheduled_posts_idempotency"
        ),
    )
    op.create_index(
        "ix_scheduled_posts_tenant_due", "scheduled_posts", ["tenant_id", "status", "scheduled_at"]
    )


def downgrade() -> None:
    op.drop_index("ix_scheduled_posts_tenant_due", table_name="scheduled_posts")
    op.drop_table("scheduled_posts")
    op.drop_table("social_accounts")
