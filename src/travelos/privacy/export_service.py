"""Approval-gated customer data export.

A request captures an exact stored-data snapshot digest and aggregate counts
(never PII) into a ``privacy.customer_export`` A1 approval. Applying the
approved request rebuilds the snapshot and refuses if anything changed, so the
data returned is exactly what a reviewer approved. Nothing is recomputed and no
outbound message or file is created.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from travelos.approval.models import ApprovalRequest
from travelos.approval.service import ApprovalService
from travelos.core.audit import Actor, AuditWriter
from travelos.core.db import DEFAULT_TENANT_ID
from travelos.privacy.binding import load_approved_request, parse_proposal, proposal_for
from travelos.privacy.errors import PrivacyConflictError
from travelos.privacy.snapshot import load_customer_snapshot

EXPORT_ACTION = "privacy.customer_export"
EXPORT_SUBJECT = "privacy_export"


@dataclass(frozen=True, slots=True)
class ExportRequestResult:
    approval: ApprovalRequest
    customer_id: UUID
    snapshot_digest: str
    counts: dict[str, int]


@dataclass(frozen=True, slots=True)
class ExportResult:
    approval_id: UUID
    customer_id: UUID
    snapshot_digest: str
    counts: dict[str, int]
    data: dict[str, Any]


class PrivacyExportService:
    def __init__(self, *, audit: AuditWriter | None = None) -> None:
        self._audit = audit or AuditWriter()

    def request_export(
        self,
        db: Session,
        *,
        customer_id: UUID,
        requested_by: UUID | None,
        reason: str | None = None,
        tenant_id: UUID = DEFAULT_TENANT_ID,
        ip: str | None = None,
        approvals: ApprovalService | None = None,
    ) -> ExportRequestResult:
        snapshot = load_customer_snapshot(db, customer_id=customer_id, tenant_id=tenant_id)
        proposal = proposal_for(snapshot, customer_id=customer_id)
        service = approvals or ApprovalService(audit=self._audit)
        submission = service.submit(
            db,
            action_type=EXPORT_ACTION,
            subject_type=EXPORT_SUBJECT,
            subject_id=customer_id,
            proposed=proposal,
            requested_by=requested_by,
            reason=reason,
            tenant_id=tenant_id,
            ip=ip,
        )
        if submission.approval is None:
            raise PrivacyConflictError("export requires an approval request")
        return ExportRequestResult(
            approval=submission.approval,
            customer_id=customer_id,
            snapshot_digest=snapshot.digest,
            counts=snapshot.counts,
        )

    def apply_export(
        self,
        db: Session,
        *,
        approval_id: UUID,
        actor: Actor,
        tenant_id: UUID = DEFAULT_TENANT_ID,
        ip: str | None = None,
    ) -> ExportResult:
        approval = load_approved_request(
            db,
            approval_id=approval_id,
            action_type=EXPORT_ACTION,
            subject_type=EXPORT_SUBJECT,
            tenant_id=tenant_id,
            lock=True,
        )
        customer_id, digest, counts = parse_proposal(approval)
        snapshot = load_customer_snapshot(db, customer_id=customer_id, tenant_id=tenant_id)
        if snapshot.digest != digest or snapshot.counts != counts:
            raise PrivacyConflictError("customer data changed since the export was approved")
        self._audit.record(
            db,
            action="privacy.customer_exported",
            actor=actor,
            subject_type=EXPORT_SUBJECT,
            subject_id=customer_id,
            after={
                "approval_id": str(approval_id),
                "snapshot_digest": snapshot.digest,
                "counts": snapshot.counts,
            },
            ip=ip,
        )
        return ExportResult(
            approval_id=approval_id,
            customer_id=customer_id,
            snapshot_digest=snapshot.digest,
            counts=snapshot.counts,
            data=snapshot.to_dict(),
        )


__all__ = [
    "EXPORT_ACTION",
    "EXPORT_SUBJECT",
    "ExportRequestResult",
    "ExportResult",
    "PrivacyExportService",
]
