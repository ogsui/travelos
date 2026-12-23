"""add pilot go-live checklist and staged channel tables

Revision ID: 0050
Revises: 0049

Owner-signed go-live evidence references and staged channel enablement records
support the live startup guard. The checklist history is append-only and holds
references only, never credentials, legal wording or customer data.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0050"
down_revision: str | None = "0049"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TENANT_DEFAULT = sa.text("'00000000-0000-0000-0000-000000000001'::uuid")
_CHANNEL_STATUSES = "'planned', 'enabled', 'rolled_back'"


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
        "pilot_go_live_checklists",
        *_common(),
        sa.Column("items", postgresql.JSONB(), nullable=False),
        sa.Column("scope", postgresql.JSONB(), nullable=False),
        sa.Column("digest", sa.String(64), nullable=False),
        sa.Column("signed_by", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "signed_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["signed_by"],
            ["users.id"],
            name="fk_pilot_go_live_checklists_signed_by_users",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_pilot_go_live_checklists"),
        sa.UniqueConstraint("tenant_id", "digest", name="uq_pilot_go_live_checklists_digest"),
    )
    op.create_index(
        "ix_pilot_go_live_checklists_tenant_signed",
        "pilot_go_live_checklists",
        ["tenant_id", "signed_at"],
    )
    op.execute(
        """
        CREATE TRIGGER pilot_go_live_checklists_block_mutation
        BEFORE UPDATE OR DELETE ON pilot_go_live_checklists
        FOR EACH ROW EXECUTE FUNCTION travelos_block_append_only()
        """
    )
    op.execute(
        """
        CREATE TRIGGER pilot_go_live_checklists_block_truncate
        BEFORE TRUNCATE ON pilot_go_live_checklists
        FOR EACH STATEMENT EXECUTE FUNCTION travelos_block_append_only()
        """
    )

    op.create_table(
        "pilot_channel_stages",
        *_common(),
        sa.Column("channel", sa.String(40), nullable=False),
        sa.Column("stage_order", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("evidence_ref", sa.String(300), nullable=False),
        sa.Column("decided_by", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "decided_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["decided_by"],
            ["users.id"],
            name="fk_pilot_channel_stages_decided_by_users",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint("stage_order >= 1", name="ck_pilot_channel_stages_order_positive"),
        sa.CheckConstraint(
            f"status IN ({_CHANNEL_STATUSES})", name="ck_pilot_channel_stages_status"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_pilot_channel_stages"),
        sa.UniqueConstraint("tenant_id", "channel", name="uq_pilot_channel_stages_channel"),
        sa.UniqueConstraint("tenant_id", "stage_order", name="uq_pilot_channel_stages_order"),
    )


def downgrade() -> None:
    op.drop_table("pilot_channel_stages")
    op.execute(
        "DROP TRIGGER IF EXISTS pilot_go_live_checklists_block_truncate ON pilot_go_live_checklists"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS pilot_go_live_checklists_block_mutation ON pilot_go_live_checklists"
    )
    op.drop_index(
        "ix_pilot_go_live_checklists_tenant_signed", table_name="pilot_go_live_checklists"
    )
    op.drop_table("pilot_go_live_checklists")
