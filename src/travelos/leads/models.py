"""Consent claims and identity-match suggestions from inbound leads."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from travelos.core.db import BaseTable

_CHANNELS = "'instagram_dm', 'messenger', 'lead_ads', 'gbp_message', 'phone_call'"

# Mapping to existing channel vocabulary happens in normalize.py; claims use the
# source channel so a human can see which surface supplied the opt-in.
_STATUSES = "'claimed', 'verified', 'rejected'"
_MATCH_STATUSES = "'suggested', 'confirmed', 'rejected'"


class LeadConsentClaim(BaseTable):
    """An unverified opt-in claim; no plaintext contact value is stored."""

    __tablename__ = "lead_consent_claims"

    channel: Mapped[str] = mapped_column(String(30), nullable=False)
    purpose: Mapped[str] = mapped_column(String(20), nullable=False)
    value_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    source: Mapped[str] = mapped_column(String(120), nullable=False)
    proof_ref: Mapped[str] = mapped_column(String(200), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="claimed", server_default="claimed"
    )
    verified_by: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        CheckConstraint(f"channel IN ({_CHANNELS})", name="ck_lead_consent_channel"),
        CheckConstraint("purpose = 'marketing'", name="ck_lead_consent_purpose"),
        CheckConstraint(f"status IN ({_STATUSES})", name="ck_lead_consent_status"),
        CheckConstraint(
            "status <> 'verified' OR (verified_by IS NOT NULL AND verified_at IS NOT NULL)",
            name="ck_lead_consent_verification",
        ),
        UniqueConstraint("tenant_id", "channel", "proof_ref", name="uq_lead_consent_proof"),
        Index("ix_lead_consent_hash", "tenant_id", "value_hash"),
    )


class LeadIdentityMatch(BaseTable):
    """A suggestion only; the LOCKED CRM merge flow performs any actual merge."""

    __tablename__ = "lead_identity_matches"

    source_channel: Mapped[str] = mapped_column(String(30), nullable=False)
    external_ref: Mapped[str] = mapped_column(String(255), nullable=False)
    contact_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("contacts.id", ondelete="SET NULL")
    )
    customer_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("customers.id", ondelete="CASCADE"), nullable=False
    )
    reasons: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="suggested", server_default="suggested"
    )
    confirmed_by: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint(f"source_channel IN ({_CHANNELS})", name="ck_lead_match_channel"),
        CheckConstraint(f"status IN ({_MATCH_STATUSES})", name="ck_lead_match_status"),
        CheckConstraint(
            "status <> 'confirmed' OR (confirmed_by IS NOT NULL AND confirmed_at IS NOT NULL)",
            name="ck_lead_match_confirmation",
        ),
        UniqueConstraint(
            "tenant_id", "source_channel", "external_ref", "customer_id", name="uq_lead_match"
        ),
        Index("ix_lead_match_customer", "tenant_id", "customer_id"),
    )


__all__ = ["LeadConsentClaim", "LeadIdentityMatch"]
