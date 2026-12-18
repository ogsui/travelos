"""add analytics digests and approval-gated recommendations

Revision ID: 0044
Revises: 0043

Digest bodies contain only traced query numbers. Recommendations are proposals
for the A1 `analytics.apply_recommendation` gate; nothing is auto-applied.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0044"
down_revision: str | None = "0043"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TENANT_DEFAULT = sa.text("'00000000-0000-0000-0000-000000000001'::uuid")
_STATUSES = "'pending_approval', 'applied', 'rejected'"
_OLD_KINDS = "'clarification', 'acknowledgement', 'sales_reply'"
_KINDS = "'clarification', 'acknowledgement', 'sales_reply', 'digest'"


def _common() -> list[sa.Column]:
    return [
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
    ]


def _user_fk(name: str) -> sa.Column:
    return sa.Column(
        name,
        postgresql.UUID(as_uuid=True),
        sa.ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )


def upgrade() -> None:
    op.create_table(
        "analytics_digests",
        *_common(),
        sa.Column("period_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("period_end", sa.DateTime(timezone=True), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("metric_count", sa.Integer(), nullable=False),
        _user_fk("created_by"),
        sa.CheckConstraint("metric_count > 0", name="ck_analytics_digests_metric_count"),
        sa.PrimaryKeyConstraint("id", name="op_pk_analytics_digests"),
    )
    op.create_index("ix_analytics_digests_period", "analytics_digests", ["tenant_id", "period_end"])

    op.create_table(
        "analytics_recommendations",
        *_common(),
        sa.Column("kind", sa.String(80), nullable=False),
        sa.Column("reason_codes", postgresql.JSONB(), nullable=False),
        sa.Column("metric_refs", postgresql.JSONB(), nullable=False),
        sa.Column("status", sa.String(20), server_default="pending_approval", nullable=False),
        sa.Column(
            "approval_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("approval_requests.id", ondelete="SET NULL"),
            nullable=True,
            unique=True,
        ),
        _user_fk("applied_by"),
        sa.Column("applied_at", sa.DateTime(timezone=True), nullable=True),
        _user_fk("created_by"),
        sa.CheckConstraint(f"status IN ({_STATUSES})", name="ck_analytics_recommendations_status"),
        sa.CheckConstraint(
            "status <> 'applied' OR (applied_by IS NOT NULL AND applied_at IS NOT NULL)",
            name="ck_analytics_recommendations_applied",
        ),
        sa.PrimaryKeyConstraint("id", name="op_pk_analytics_recommendations"),
    )
    op.create_index(
        "ix_analytics_recommendations_status",
        "analytics_recommendations",
        ["tenant_id", "status"],
    )

    op.drop_constraint("ck_message_drafts_kind", "message_drafts", type_="check")
    op.create_check_constraint("ck_message_drafts_kind", "message_drafts", f"kind IN ({_KINDS})")


def downgrade() -> None:
    op.drop_constraint("ck_message_drafts_kind", "message_drafts", type_="check")
    op.create_check_constraint(
        "ck_message_drafts_kind", "message_drafts", f"kind IN ({_OLD_KINDS})"
    )
    op.drop_index("ix_analytics_recommendations_status", table_name="analytics_recommendations")
    op.drop_index("ix_analytics_digests_period", table_name="analytics_digests")
    op.drop_table("analytics_recommendations")
    op.drop_table("analytics_digests")
