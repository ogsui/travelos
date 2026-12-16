"""add lead source attribution

Revision ID: 0039
Revises: 0038

One row per web-form inquiry, even when the visitor supplied no campaign data.
A referrer is stored as an origin only; path, query and fragment are dropped so
a visitor's personal data cannot be captured through a URL.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0039"
down_revision: str | None = "0038"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TENANT_DEFAULT = sa.text("'00000000-0000-0000-0000-000000000001'::uuid")


def upgrade() -> None:
    op.create_table(
        "lead_attribution",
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
            "inquiry_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("inquiries.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("utm_source", sa.String(200), nullable=True),
        sa.Column("utm_medium", sa.String(200), nullable=True),
        sa.Column("utm_campaign", sa.String(200), nullable=True),
        sa.Column("utm_term", sa.String(200), nullable=True),
        sa.Column("utm_content", sa.String(200), nullable=True),
        sa.Column("referrer", sa.String(500), nullable=True),
        sa.Column("referral_code", sa.String(64), nullable=True),
        sa.Column(
            "captured_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name="op_pk_lead_attribution"),
        sa.UniqueConstraint("tenant_id", "inquiry_id", name="uq_lead_attribution_inquiry"),
    )
    op.create_index(
        "ix_lead_attribution_campaign", "lead_attribution", ["tenant_id", "utm_campaign"]
    )
    op.create_index(
        "ix_lead_attribution_referral", "lead_attribution", ["tenant_id", "referral_code"]
    )


def downgrade() -> None:
    op.drop_index("ix_lead_attribution_referral", table_name="lead_attribution")
    op.drop_index("ix_lead_attribution_campaign", table_name="lead_attribution")
    op.drop_table("lead_attribution")
