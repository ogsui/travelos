"""add lead consent claims and identity match suggestions

Revision ID: 0043
Revises: 0042

Consent claims store hashes only, never a plaintext email or phone. Identity
rows are suggestions for a human; the LOCKED CRM merge flow remains the only
way to combine two customers.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0043"
down_revision: str | None = "0042"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TENANT_DEFAULT = sa.text("'00000000-0000-0000-0000-000000000001'::uuid")
_CHANNELS = "'instagram_dm', 'messenger', 'lead_ads', 'gbp_message', 'phone_call'"
_STATUSES = "'claimed', 'verified', 'rejected'"
_MATCH_STATUSES = "'suggested', 'confirmed', 'rejected'"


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
        "lead_consent_claims",
        *_common(),
        sa.Column("channel", sa.String(30), nullable=False),
        sa.Column("purpose", sa.String(20), nullable=False),
        sa.Column("value_hash", sa.String(64), nullable=False),
        sa.Column("source", sa.String(120), nullable=False),
        sa.Column("proof_ref", sa.String(200), nullable=False),
        sa.Column("status", sa.String(20), server_default="claimed", nullable=False),
        _user_fk("verified_by"),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "recorded_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(f"channel IN ({_CHANNELS})", name="ck_lead_consent_channel"),
        sa.CheckConstraint("purpose = 'marketing'", name="ck_lead_consent_purpose"),
        sa.CheckConstraint(f"status IN ({_STATUSES})", name="ck_lead_consent_status"),
        sa.CheckConstraint(
            "status <> 'verified' OR (verified_by IS NOT NULL AND verified_at IS NOT NULL)",
            name="ck_lead_consent_verification",
        ),
        sa.PrimaryKeyConstraint("id", name="op_pk_lead_consent_claims"),
        sa.UniqueConstraint("tenant_id", "channel", "proof_ref", name="uq_lead_consent_proof"),
    )
    op.create_index("ix_lead_consent_hash", "lead_consent_claims", ["tenant_id", "value_hash"])

    op.create_table(
        "lead_identity_matches",
        *_common(),
        sa.Column("source_channel", sa.String(30), nullable=False),
        sa.Column("external_ref", sa.String(255), nullable=False),
        sa.Column(
            "contact_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("contacts.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "customer_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("customers.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("reasons", postgresql.JSONB(), nullable=False),
        sa.Column("status", sa.String(20), server_default="suggested", nullable=False),
        _user_fk("confirmed_by"),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(f"source_channel IN ({_CHANNELS})", name="ck_lead_match_channel"),
        sa.CheckConstraint(f"status IN ({_MATCH_STATUSES})", name="ck_lead_match_status"),
        sa.CheckConstraint(
            "status <> 'confirmed' OR (confirmed_by IS NOT NULL AND confirmed_at IS NOT NULL)",
            name="ck_lead_match_confirmation",
        ),
        sa.PrimaryKeyConstraint("id", name="op_pk_lead_identity_matches"),
        sa.UniqueConstraint(
            "tenant_id", "source_channel", "external_ref", "customer_id", name="uq_lead_match"
        ),
    )
    op.create_index("ix_lead_match_customer", "lead_identity_matches", ["tenant_id", "customer_id"])


def downgrade() -> None:
    op.drop_index("ix_lead_match_customer", table_name="lead_identity_matches")
    op.drop_index("ix_lead_consent_hash", table_name="lead_consent_claims")
    op.drop_table("lead_identity_matches")
    op.drop_table("lead_consent_claims")
