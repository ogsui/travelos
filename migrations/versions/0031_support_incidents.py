"""add support incidents for disruptions and complaints

Revision ID: 0031
Revises: 0030

Incidents store typed codes and source references only. Customer message text
is never copied here; replies use the existing encrypted message_drafts table.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0031"
down_revision: str | None = "0030"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TENANT_DEFAULT = sa.text("'00000000-0000-0000-0000-000000000001'::uuid")
_KINDS = "'disruption', 'complaint'"
_SEVERITIES = "'normal', 'high', 'urgent'"


def upgrade() -> None:
    op.create_table(
        "support_incidents",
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
            sa.ForeignKey("bookings.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("signal_code", sa.String(80), nullable=False),
        sa.Column("source_ref", sa.String(200), nullable=False),
        sa.Column("severity", sa.String(20), nullable=False, server_default="normal"),
        sa.Column("status", sa.String(20), nullable=False, server_default="open"),
        sa.Column("detected_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.CheckConstraint(f"kind IN ({_KINDS})", name="ck_support_incidents_kind"),
        sa.CheckConstraint(f"severity IN ({_SEVERITIES})", name="ck_support_incidents_severity"),
        sa.CheckConstraint(
            "status IN ('open', 'in_progress', 'closed')", name="ck_support_incidents_status"
        ),
        sa.PrimaryKeyConstraint("id", name="op_pk_support_incidents"),
    )
    op.create_index(
        "ix_support_incidents_tenant_kind", "support_incidents", ["tenant_id", "kind", "status"]
    )


def downgrade() -> None:
    op.drop_index("ix_support_incidents_tenant_kind", table_name="support_incidents")
    op.drop_table("support_incidents")
