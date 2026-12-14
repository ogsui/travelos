"""add travel document bundles and customer portal links

Revision ID: 0028
Revises: 0027

Only a hash of each magic-link token is stored. Links expire and can be revoked;
a bundle cannot be exposed through a link until its consistency check passes.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0028"
down_revision: str | None = "0027"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TENANT_DEFAULT = sa.text("'00000000-0000-0000-0000-000000000001'::uuid")
_KINDS = "'itinerary', 'ticket', 'voucher', 'checklist', 'emergency'"
_STATUSES = "'draft', 'checked', 'needs_human', 'issued'"


def upgrade() -> None:
    op.create_table(
        "travel_document_bundles",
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
        sa.Column("status", sa.String(length=20), nullable=False, server_default="draft"),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(f"status IN ({_STATUSES})", name="ck_bundles_status"),
        sa.PrimaryKeyConstraint("id", name="op_pk_travel_document_bundles"),
    )
    op.create_index(
        "ix_bundles_tenant_booking", "travel_document_bundles", ["tenant_id", "booking_id"]
    )

    op.create_table(
        "travel_documents",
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
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("reference", sa.String(length=200), nullable=False),
        sa.Column("data", postgresql.JSONB(), nullable=False),
        sa.CheckConstraint(f"kind IN ({_KINDS})", name="ck_travel_documents_kind"),
        sa.PrimaryKeyConstraint("id", name="op_pk_travel_documents"),
    )
    op.create_index(
        "ix_travel_documents_tenant_bundle", "travel_documents", ["tenant_id", "bundle_id"]
    )

    op.create_table(
        "portal_links",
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
        sa.Column("token_hash", sa.CHAR(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.CheckConstraint("length(btrim(token_hash)) = 64", name="ck_portal_links_hash"),
        sa.PrimaryKeyConstraint("id", name="op_pk_portal_links"),
        sa.UniqueConstraint("tenant_id", "token_hash", name="uq_portal_links_tenant_hash"),
    )


def downgrade() -> None:
    op.drop_table("portal_links")
    op.drop_index("ix_travel_documents_tenant_bundle", table_name="travel_documents")
    op.drop_table("travel_documents")
    op.drop_index("ix_bundles_tenant_booking", table_name="travel_document_bundles")
    op.drop_table("travel_document_bundles")
