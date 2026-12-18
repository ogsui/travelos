"""Lead intake: encrypted channel messages, claims, attribution and matches.

Nothing here merges customers or grants real marketing consent. An opt-in claim
is stored as a hash with a proof reference, and cross-channel matches are only
suggestions for the existing human-confirmed CRM merge flow.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from travelos.channels.models import Conversation
from travelos.channels.service import ChannelService, InboundMessage, InboundResult
from travelos.core.audit import Actor, AuditWriter
from travelos.core.clock import Clock, SystemClock
from travelos.core.db import DEFAULT_TENANT_ID
from travelos.core.models import HumanTask
from travelos.crm.fingerprints import ContactFingerprinter
from travelos.crm.models import Contact, Customer
from travelos.inquiry.attribution import LeadAttribution
from travelos.inquiry.attribution_service import link_web_form_submission
from travelos.inquiry.models import Inquiry
from travelos.leads.models import LeadConsentClaim, LeadIdentityMatch
from travelos.leads.normalize import LeadMessage

_MATCH_TASK = "crm.identity_match_suggested"


class LeadCaptureError(RuntimeError):
    """Base class for expected lead-capture failures."""


@dataclass(frozen=True, slots=True)
class IngestResult:
    message: InboundResult
    inquiry: Inquiry | None
    duplicate: bool
    claims: tuple[LeadConsentClaim, ...]
    matches: tuple[LeadIdentityMatch, ...]


class LeadCaptureService:
    def __init__(
        self,
        db: Session,
        *,
        tenant_id: UUID = DEFAULT_TENANT_ID,
        audit: AuditWriter | None = None,
        channels: ChannelService | None = None,
        clock: Clock | None = None,
    ) -> None:
        self._db = db
        self._tenant_id = tenant_id
        self._audit = audit or AuditWriter()
        self._channels = channels or ChannelService()
        self._clock = clock or SystemClock()
        self._fingerprinter = ContactFingerprinter()

    def ingest(self, lead: LeadMessage) -> IngestResult:
        external_id = f"{lead.channel}:{lead.external_id}"
        result = self._channels.receive(
            self._db,
            event=InboundMessage(
                channel=lead.mapped_channel,
                external_id=external_id,
                external_thread_id=f"{lead.channel}:{lead.thread_id}",
                body=lead.body,
                occurred_at=lead.occurred_at,
            ),
            tenant_id=self._tenant_id,
        )
        inquiry: Inquiry | None = None
        if not result.duplicate:
            linked = link_web_form_submission(
                self._db,
                result=result,
                attribution=LeadAttribution(
                    utm_source=lead.utm_source,
                    utm_medium=lead.utm_medium,
                    utm_campaign=lead.utm_campaign,
                    utm_term=lead.utm_term,
                    utm_content=lead.utm_content,
                    referrer=lead.referrer,
                    referral_code=lead.referral_code,
                ),
                audit=self._audit,
            )
            inquiry = linked.inquiry
            self._audit.record(
                self._db,
                action="lead.captured",
                actor=Actor.system(),
                subject_type="conversation",
                subject_id=result.conversation.id,
                after={
                    "channel": lead.channel,
                    "inquiry_id": str(inquiry.id) if inquiry is not None else None,
                },
            )

        claims: list[LeadConsentClaim] = []
        if lead.consent_marketing and not result.duplicate:
            value = lead.claimed_email or lead.claimed_phone
            if value is None:
                raise LeadCaptureError("consent claim needs a claimed email or phone")
            claim = LeadConsentClaim(
                tenant_id=self._tenant_id,
                channel=lead.channel,
                purpose="marketing",
                value_hash=self._fingerprinter.keyed_digest("lead-consent", value.encode("utf-8")),
                source="webhook-claim",
                proof_ref=lead.external_id,
                status="claimed",
            )
            self._db.add(claim)
            self._db.flush()
            claims.append(claim)
            self._audit.record(
                self._db,
                action="lead.consent_claimed",
                actor=Actor.system(),
                subject_type="lead_consent_claim",
                subject_id=claim.id,
                after={"channel": lead.channel, "purpose": "marketing"},
            )

        matches: list[LeadIdentityMatch] = []
        if not result.duplicate:
            matches = self._suggest_matches(lead, result.conversation)
        self._db.flush()
        return IngestResult(
            message=result,
            inquiry=inquiry,
            duplicate=result.duplicate,
            claims=tuple(claims),
            matches=tuple(matches),
        )

    def _suggest_matches(
        self, lead: LeadMessage, conversation: Conversation
    ) -> list[LeadIdentityMatch]:
        candidates: dict[UUID, tuple[UUID | None, tuple[str, ...]]] = {}
        for channel, value in (
            ("phone", lead.claimed_phone),
            ("email", lead.claimed_email),
        ):
            if value is None:
                continue
            digest = self._fingerprinter.fingerprint(channel, value)
            rows = self._db.execute(
                select(Contact).where(
                    Contact.tenant_id == self._tenant_id, Contact.value_hash == digest
                )
            ).scalars()
            for contact in rows:
                customer = self._db.get(Customer, contact.customer_id)
                if customer is None or customer.tenant_id != self._tenant_id:
                    continue
                if customer.merged_into_customer_id is not None:
                    continue
                previous_contact, reasons = candidates.get(customer.id, (None, ()))
                code = f"same_{channel}_fingerprint"
                candidates[customer.id] = (
                    previous_contact or contact.id,
                    reasons if code in reasons else (*reasons, code),
                )

        created: list[LeadIdentityMatch] = []
        for customer_id, (contact_id, reasons) in candidates.items():
            existing = self._db.execute(
                select(LeadIdentityMatch).where(
                    LeadIdentityMatch.tenant_id == self._tenant_id,
                    LeadIdentityMatch.source_channel == lead.channel,
                    LeadIdentityMatch.external_ref == lead.external_id,
                    LeadIdentityMatch.customer_id == customer_id,
                )
            ).scalar_one_or_none()
            if existing is not None:
                created.append(existing)
                continue
            match = LeadIdentityMatch(
                tenant_id=self._tenant_id,
                source_channel=lead.channel,
                external_ref=lead.external_id,
                contact_id=contact_id,
                customer_id=customer_id,
                reasons=list(reasons),
                status="suggested",
            )
            self._db.add(match)
            created.append(match)
            self._audit.record(
                self._db,
                action="lead.identity_match_suggested",
                actor=Actor.system(),
                subject_type="customer",
                subject_id=customer_id,
                after={"reasons": list(reasons), "channel": lead.channel},
            )
        if created:
            self._db.add(
                HumanTask(
                    tenant_id=self._tenant_id,
                    task_type=_MATCH_TASK,
                    subject_type="conversation",
                    subject_id=conversation.id,
                    title="Review possible cross-channel identity match",
                    assignee_role="agent",
                    priority="normal",
                )
            )
        return created

    def confirm_match(self, match_id: UUID, *, reviewer_id: UUID) -> LeadIdentityMatch:
        """Record human confirmation of a suggestion; never merge customers here."""

        match = self._db.execute(
            select(LeadIdentityMatch).where(
                LeadIdentityMatch.id == match_id, LeadIdentityMatch.tenant_id == self._tenant_id
            )
        ).scalar_one_or_none()
        if match is None or match.status != "suggested":
            raise LeadCaptureError("match_not_suggested")
        match.status = "confirmed"
        match.confirmed_by = reviewer_id
        match.confirmed_at = self._clock.now()
        self._db.flush()
        self._audit.record(
            self._db,
            action="lead.identity_match_confirmed",
            actor=Actor.user(reviewer_id),
            subject_type="lead_identity_match",
            subject_id=match.id,
            after={"customer_id": str(match.customer_id)},
        )
        self._db.flush()
        return match


__all__ = ["IngestResult", "LeadCaptureError", "LeadCaptureService"]
