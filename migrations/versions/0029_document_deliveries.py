"""add document delivery requests

Revision ID: 0029
Revises: 0028

A delivery is a request behind an existing documents.send approval. Nothing is
sent by this system: channels, consent and the A2 human gate remain in force.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0029"
down_revision: str | None = "0028"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TENANT_DEFAULT = sa.text("'00000000-0000-0000-0000-000000000001'::uuid")


def upgrade() -> None:
    op.create_table(
        "document_deliveries",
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
            "bundle_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("travel_document_bundles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("channel", sa.String(20), nullable=False),
        sa.Column("approval_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="pending_approval"),
        sa.Column("requested_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.CheckConstraint(
            "channel IN ('whatsapp', 'email', 'sms', 'phone', 'web_form')",
            name="ck_document_deliveries_channel",
        ),
        sa.CheckConstraint(
            "status IN ('pending_approval', 'approved', 'sent')",
            name="ck_document_deliveries_status",
        ),
        sa.PrimaryKeyConstraint("id", name="op_pk_document_deliveries"),
    )
    op.create_index(
        "ix_document_deliveries_tenant_bundle", "document_deliveries", ["tenant_id", "bundle_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_document_deliveries_tenant_bundle", table_name="document_deliveries")
    op.drop_table("document_deliveries")
