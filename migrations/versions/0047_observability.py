"""add ops alerts and rehearsal records

Revision ID: 0047
Revises: 0046

Alerts are idempotent per kind/open status. Backup/rollback rehearsals use only
mock adapters until the owner supplies hosting and backup configuration.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0047"
down_revision: str | None = "0046"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TENANT_DEFAULT = sa.text("'00000000-0000-0000-0000-000000000001'::uuid")
_ALERT_STATUSES = "'open', 'acknowledged', 'resolved'"
_DRILL_KINDS = "'backup_restore', 'rollback'"
_DRILL_STATUSES = "'passed', 'failed'"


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
        "ops_alerts",
        *_common(),
        sa.Column("kind", sa.String(40), nullable=False),
        sa.Column("severity", sa.String(20), nullable=False),
        sa.Column("status", sa.String(20), server_default="open", nullable=False),
        sa.Column("reason_codes", postgresql.JSONB(), nullable=False),
        sa.Column("metric_snapshot", postgresql.JSONB(), nullable=False),
        sa.CheckConstraint(f"status IN ({_ALERT_STATUSES})", name="ck_ops_alerts_status"),
        sa.PrimaryKeyConstraint("id", name="op_pk_ops_alerts"),
        sa.UniqueConstraint("tenant_id", "kind", "status", name="uq_ops_alerts_kind"),
    )

    op.create_table(
        "ops_drills",
        *_common(),
        sa.Column("kind", sa.String(30), nullable=False),
        sa.Column("digest", sa.String(200), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("external_ref", sa.String(300), nullable=False),
        sa.Column("performed_by_role", sa.String(20), nullable=False),
        sa.CheckConstraint(f"kind IN ({_DRILL_KINDS})", name="ck_ops_drills_kind"),
        sa.CheckConstraint(f"status IN ({_DRILL_STATUSES})", name="ck_ops_drills_status"),
        sa.PrimaryKeyConstraint("id", name="op_pk_ops_drills"),
        sa.UniqueConstraint("tenant_id", "kind", "digest", name="uq_ops_drills_digest"),
    )


def downgrade() -> None:
    op.drop_table("ops_drills")
    op.drop_table("ops_alerts")
