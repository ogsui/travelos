"""add manager alerts and graduation proposals

Revision ID: 0045
Revises: 0044

Alerts are idempotent per subject and never change workflow state. Graduation
rows are owner-facing proposals only; the stored autonomy policy is untouched.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0045"
down_revision: str | None = "0044"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TENANT_DEFAULT = sa.text("'00000000-0000-0000-0000-000000000001'::uuid")
_KINDS = "'sla_breach', 'stuck_workflow', 'dlq_review', 'routing_digest', 'urgent_page'"
_SEVERITIES = "'normal', 'high', 'urgent'"
_STATUSES = "'open', 'acknowledged', 'resolved'"
_PROPOSAL_STATUSES = "'pending_owner', 'approved', 'rejected'"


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


def upgrade() -> None:
    op.create_table(
        "manager_alerts",
        *_common(),
        sa.Column("kind", sa.String(30), nullable=False),
        sa.Column("subject_type", sa.String(80), nullable=False),
        sa.Column("subject_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("severity", sa.String(20), server_default="normal", nullable=False),
        sa.Column("status", sa.String(20), server_default="open", nullable=False),
        sa.Column("reason_codes", postgresql.JSONB(), nullable=False),
        sa.Column("details", postgresql.JSONB(), nullable=False),
        sa.CheckConstraint(f"kind IN ({_KINDS})", name="ck_manager_alerts_kind"),
        sa.CheckConstraint(f"severity IN ({_SEVERITIES})", name="ck_manager_alerts_severity"),
        sa.CheckConstraint(f"status IN ({_STATUSES})", name="ck_manager_alerts_status"),
        sa.PrimaryKeyConstraint("id", name="op_pk_manager_alerts"),
        sa.UniqueConstraint(
            "tenant_id", "kind", "subject_id", "status", name="uq_manager_alerts_subject"
        ),
    )
    op.create_index(
        "ix_manager_alerts_status", "manager_alerts", ["tenant_id", "status", "severity"]
    )

    op.create_table(
        "graduation_proposals",
        *_common(),
        sa.Column("action_type", sa.String(120), nullable=False),
        sa.Column("direction", sa.String(20), nullable=False),
        sa.Column("from_level", sa.CHAR(2), nullable=False),
        sa.Column("to_level", sa.CHAR(2), nullable=False),
        sa.Column("reason_codes", postgresql.JSONB(), nullable=False),
        sa.Column("evidence", postgresql.JSONB(), nullable=False),
        sa.Column("status", sa.String(20), server_default="pending_owner", nullable=False),
        sa.Column(
            "decided_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("direction IN ('promote', 'demote')", name="ck_graduation_direction"),
        sa.CheckConstraint(f"status IN ({_PROPOSAL_STATUSES})", name="ck_graduation_status"),
        sa.CheckConstraint(
            "status = 'pending_owner' OR (decided_by IS NOT NULL AND decided_at IS NOT NULL)",
            name="ck_graduation_decision",
        ),
        sa.PrimaryKeyConstraint("id", name="op_pk_graduation_proposals"),
    )
    op.create_index("ix_graduation_status", "graduation_proposals", ["tenant_id", "status"])


def downgrade() -> None:
    op.drop_index("ix_graduation_status", table_name="graduation_proposals")
    op.drop_index("ix_manager_alerts_status", table_name="manager_alerts")
    op.drop_table("graduation_proposals")
    op.drop_table("manager_alerts")
