"""Approval-gated customer erasure.

Erasure is a LOCKED owner-only action (``privacy.customer_delete``). Applying
an approved request anonymises the customer's personal fields in place, withdraws
every granted consent, and keeps issued invoices, ledger entries, bookings and
audit rows intact. One ``privacy_erasures`` journal row records the applied
approval, customer, snapshot digest and aggregate counts; it contains no PII.

Applying the same approval twice is idempotent. A different approval for an
already-erased customer is refused.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from travelos.approval.models import ApprovalRequest
from travelos.approval.service import ApprovalService
from travelos.channels.models import Conversation, Message
from travelos.conversation.models import ConversationHandoff
from travelos.core.audit import Actor, AuditWriter
from travelos.core.db import DEFAULT_TENANT_ID
from travelos.crm.consent import ConsentService
from travelos.crm.models import Consent, Contact, Customer, Traveller
from travelos.inquiry.models import Inquiry, MessageDraft
from travelos.privacy.binding import load_approved_request, parse_proposal, proposal_for
from travelos.privacy.errors import (
    PrivacyConflictError,
    PrivacyPermissionError,
    PrivacyValidationError,
)
from travelos.privacy.models import PrivacyErasure
from travelos.privacy.snapshot import CustomerSnapshot, load_customer_snapshot

ERASURE_ACTION = "privacy.customer_delete"
ERASURE_SUBJECT = "privacy_erasure"
_ERASED_BODY = "[erased]"


@dataclass(frozen=True, slots=True)
class ErasureRequestResult:
    approval: ApprovalRequest
    customer_id: UUID
    snapshot_digest: str
    counts: dict[str, int]


@dataclass(frozen=True, slots=True)
class ErasureResult:
    approval_id: UUID
    customer_id: UUID
    snapshot_digest: str
    counts: dict[str, int]
    already_applied: bool


class PrivacyErasureService:
    def __init__(self, *, audit: AuditWriter | None = None) -> None:
        self._audit = audit or AuditWriter()
        self._consents = ConsentService(audit=self._audit)

    def request_erasure(
        self,
        db: Session,
        *,
        customer_id: UUID,
        requested_by: UUID | None,
        reason: str | None = None,
        tenant_id: UUID = DEFAULT_TENANT_ID,
        ip: str | None = None,
        approvals: ApprovalService | None = None,
    ) -> ErasureRequestResult:
        snapshot = load_customer_snapshot(db, customer_id=customer_id, tenant_id=tenant_id)
        proposal = proposal_for(snapshot, customer_id=customer_id)
        service = approvals or ApprovalService(audit=self._audit)
        submission = service.submit(
            db,
            action_type=ERASURE_ACTION,
            subject_type=ERASURE_SUBJECT,
            subject_id=customer_id,
            proposed=proposal,
            requested_by=requested_by,
            reason=reason,
            tenant_id=tenant_id,
            ip=ip,
        )
        if submission.approval is None:
            raise PrivacyConflictError("erasure requires an approval request")
        return ErasureRequestResult(
            approval=submission.approval,
            customer_id=customer_id,
            snapshot_digest=snapshot.digest,
            counts=snapshot.counts,
        )

    def apply_erasure(
        self,
        db: Session,
        *,
        approval_id: UUID,
        actor: Actor,
        actor_role: str,
        tenant_id: UUID = DEFAULT_TENANT_ID,
        ip: str | None = None,
    ) -> ErasureResult:
        if actor_role != "owner":
            raise PrivacyPermissionError("customer erasure requires the owner role")

        approval = load_approved_request(
            db,
            approval_id=approval_id,
            action_type=ERASURE_ACTION,
            subject_type=ERASURE_SUBJECT,
            tenant_id=tenant_id,
            lock=True,
        )
        customer_id, digest, counts = parse_proposal(approval)

        existing = db.execute(
            select(PrivacyErasure)
            .where(
                PrivacyErasure.tenant_id == tenant_id,
                PrivacyErasure.approval_id == approval_id,
            )
            .with_for_update()
        ).scalar_one_or_none()
        if existing is not None:
            stored = _stored_counts(existing)
            return ErasureResult(
                approval_id=approval_id,
                customer_id=existing.customer_id,
                snapshot_digest=existing.snapshot_digest,
                counts=stored,
                already_applied=True,
            )

        already = db.execute(
            select(PrivacyErasure.id).where(
                PrivacyErasure.tenant_id == tenant_id,
                PrivacyErasure.customer_id == customer_id,
            )
        ).scalar_one_or_none()
        if already is not None:
            raise PrivacyConflictError("customer was already erased by a different approval")

        snapshot = load_customer_snapshot(
            db,
            customer_id=customer_id,
            tenant_id=tenant_id,
            lock=True,
        )
        if snapshot.digest != digest or snapshot.counts != counts:
            raise PrivacyConflictError("customer data changed since the erasure was approved")

        self._anonymise(db, snapshot=snapshot, customer_id=customer_id, actor=actor)
        now = datetime.now(UTC)
        journal = PrivacyErasure(
            tenant_id=tenant_id,
            approval_id=approval_id,
            customer_id=customer_id,
            snapshot_digest=digest,
            summary={"counts": counts, "snapshot_digest": digest},
            applied_by=actor.id if actor.type == "user" else None,
            applied_at=now,
        )
        db.add(journal)
        db.flush()
        self._audit.record(
            db,
            action="privacy.customer_erased",
            actor=actor,
            subject_type=ERASURE_SUBJECT,
            subject_id=customer_id,
            after={
                "approval_id": str(approval_id),
                "erasure_id": str(journal.id),
                "snapshot_digest": digest,
                "counts": counts,
            },
            ip=ip,
        )
        return ErasureResult(
            approval_id=approval_id,
            customer_id=customer_id,
            snapshot_digest=digest,
            counts=counts,
            already_applied=False,
        )

    def _anonymise(
        self,
        db: Session,
        *,
        snapshot: CustomerSnapshot,
        customer_id: UUID,
        actor: Actor,
    ) -> None:
        customer = db.get(Customer, customer_id)
        if customer is None:
            raise PrivacyValidationError("customer disappeared during erasure")
        customer.display_name = f"[erased:{customer.id}]"
        customer.segment = None
        customer.owner_user_id = None

        contacts = list(
            db.execute(
                select(Contact)
                .where(Contact.id.in_([UUID(row["id"]) for row in snapshot.contacts]))
                .order_by(Contact.id)
            ).scalars()
        )
        for contact in contacts:
            contact.value = f"[erased:{contact.id}]"
            contact.value_hash = None
            contact.verified = False
            contact.language = None

        consents = list(
            db.execute(
                select(Consent)
                .where(Consent.id.in_([UUID(row["id"]) for row in snapshot.consents]))
                .order_by(Consent.id)
            ).scalars()
        )
        for consent in consents:
            if consent.status == "granted":
                self._consents.withdraw(
                    db,
                    consent_id=consent.id,
                    actor=actor,
                    tenant_id=customer.tenant_id,
                )

        travellers = list(
            db.execute(
                select(Traveller)
                .where(Traveller.id.in_([UUID(row["id"]) for row in snapshot.travellers]))
                .order_by(Traveller.id)
            ).scalars()
        )
        for traveller in travellers:
            traveller.full_name_as_passport = None
            traveller.dob = None
            traveller.gender = None
            traveller.passport_no = None
            traveller.passport_expiry = None
            traveller.nationality = None
            traveller.is_minor = False
            traveller.meal_pref = None
            traveller.seat_pref = None

        conversations = list(
            db.execute(
                select(Conversation)
                .where(Conversation.id.in_([UUID(row["id"]) for row in snapshot.conversations]))
                .order_by(Conversation.id)
            ).scalars()
        )
        for conversation in conversations:
            conversation.external_thread_id = f"[erased:{conversation.id}]"

        messages = list(
            db.execute(
                select(Message)
                .where(Message.id.in_([UUID(row["id"]) for row in snapshot.messages]))
                .order_by(Message.id)
            ).scalars()
        )
        for message in messages:
            message.body = _ERASED_BODY
            message.media_refs = []

        drafts = list(
            db.execute(
                select(MessageDraft)
                .where(MessageDraft.id.in_([UUID(row["id"]) for row in snapshot.message_drafts]))
                .order_by(MessageDraft.id)
            ).scalars()
        )
        for draft in drafts:
            draft.body = _ERASED_BODY

        handoffs = list(
            db.execute(
                select(ConversationHandoff)
                .where(
                    ConversationHandoff.id.in_(
                        [UUID(row["id"]) for row in snapshot.conversation_handoffs]
                    )
                )
                .order_by(ConversationHandoff.id)
            ).scalars()
        )
        for handoff in handoffs:
            handoff.summary = _ERASED_BODY

        # Keep the inquiry rows (workflow history) but clear free-text notes.
        inquiries = list(
            db.execute(
                select(Inquiry)
                .where(Inquiry.id.in_([UUID(row["id"]) for row in snapshot.inquiries]))
                .order_by(Inquiry.id)
            ).scalars()
        )
        for inquiry in inquiries:
            inquiry.lost_reason = None
        db.flush()


def _stored_counts(journal: PrivacyErasure) -> dict[str, int]:
    summary: dict[str, Any] = journal.summary or {}
    raw = summary.get("counts")
    if not isinstance(raw, dict):
        return {}
    return {str(key): int(value) for key, value in raw.items() if isinstance(value, int)}


__all__ = [
    "ERASURE_ACTION",
    "ERASURE_SUBJECT",
    "ErasureRequestResult",
    "ErasureResult",
    "PrivacyErasureService",
]
