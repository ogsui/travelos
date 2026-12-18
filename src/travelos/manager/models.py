"""Manager alerts and graduation proposals (task 035)."""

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
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from travelos.core.db import BaseTable

_KINDS = "'sla_breach', 'stuck_workflow', 'dlq_review', 'routing_digest', 'urgent_page'"
_SEVERITIES = "'normal', 'high', 'urgent'"
_STATUSES = "'open', 'acknowledged', 'resolved'"
_PROPOSAL_STATUSES = "'pending_owner', 'approved', 'rejected'"


class ManagerAlert(BaseTable):
    __tablename__ = "manager_alerts"

    kind: Mapped[str] = mapped_column(String(30), nullable=False)
    subject_type: Mapped[str] = mapped_column(String(80), nullable=False)
    subject_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    severity: Mapped[str] = mapped_column(
        String(20), nullable=False, default="normal", server_default="normal"
    )
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="open", server_default="open"
    )
    reason_codes: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    details: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)

    __table_args__ = (
        CheckConstraint(f"kind IN ({_KINDS})", name="ck_manager_alerts_kind"),
        CheckConstraint(f"severity IN ({_SEVERITIES})", name="ck_manager_alerts_severity"),
        CheckConstraint(f"status IN ({_STATUSES})", name="ck_manager_alerts_status"),
        UniqueConstraint(
            "tenant_id", "kind", "subject_id", "status", name="uq_manager_alerts_subject"
        ),
        Index("ix_manager_alerts_status", "tenant_id", "status", "severity"),
    )


class GraduationProposal(BaseTable):
    __tablename__ = "graduation_proposals"

    action_type: Mapped[str] = mapped_column(String(120), nullable=False)
    direction: Mapped[str] = mapped_column(String(20), nullable=False)
    from_level: Mapped[str] = mapped_column(String(2), nullable=False)
    to_level: Mapped[str] = mapped_column(String(2), nullable=False)
    reason_codes: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    evidence: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="pending_owner",
        server_default="pending_owner",
    )
    decided_by: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint("direction IN ('promote', 'demote')", name="ck_graduation_direction"),
        CheckConstraint(f"status IN ({_PROPOSAL_STATUSES})", name="ck_graduation_status"),
        CheckConstraint(
            "status = 'pending_owner' OR (decided_by IS NOT NULL AND decided_at IS NOT NULL)",
            name="ck_graduation_decision",
        ),
        Index("ix_graduation_status", "tenant_id", "status"),
    )


__all__ = ["GraduationProposal", "ManagerAlert"]
