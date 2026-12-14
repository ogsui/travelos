"""Campaign preparation: consent-filtered audiences, templates and A/B assignment.

No message is sent and no audience is auto-approved. A contact without consent
for the channel/purpose is recorded as excluded, never targeted.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from travelos.approval.models import ApprovalRequest
from travelos.approval.service import ApprovalService
from travelos.core.audit import Actor, AuditWriter
from travelos.core.db import DEFAULT_TENANT_ID
from travelos.crm.consent import ConsentService
from travelos.outreach.models import Campaign, CampaignAudience, CampaignTemplate

_CHANNELS = frozenset({"whatsapp", "email", "sms", "phone", "web_form"})


class OutreachError(Exception):
    """Base class for expected outreach failures."""


class OutreachConfigError(OutreachError):
    """Approved template/provider config is missing; fail closed."""


def variant_for(campaign_id: UUID, contact_id: UUID, variants: int = 2) -> str:
    """Deterministic A/B assignment from ids; no random state or LLM."""

    if variants not in (1, 2):
        raise OutreachError("only A/B (or a single variant) is supported")
    if variants == 1:
        return "A"
    digest = hashlib.sha256(f"{campaign_id}:{contact_id}".encode()).hexdigest()
    return "B" if int(digest[:8], 16) % 2 else "A"


class OutreachService:
    def __init__(
        self,
        db: Session,
        *,
        tenant_id: UUID = DEFAULT_TENANT_ID,
        audit: AuditWriter | None = None,
        approvals: ApprovalService | None = None,
    ) -> None:
        self._db = db
        self._tenant_id = tenant_id
        self._audit = audit or AuditWriter()
        self._approvals = approvals or ApprovalService()

    def campaign(self, campaign_id: UUID) -> Campaign:
        row = (
            self._db.execute(
                select(Campaign).where(
                    Campaign.id == campaign_id, Campaign.tenant_id == self._tenant_id
                )
            )
            .scalars()
            .first()
        )
        if row is None:
            raise OutreachError("campaign_not_found")
        return row

    def create_campaign(self, *, name: str, channel: str, created_by: UUID) -> Campaign:
        if not name.strip() or channel not in _CHANNELS:
            raise OutreachError("a campaign needs a name and supported channel")
        row = Campaign(
            tenant_id=self._tenant_id,
            name=name.strip(),
            channel=channel,
            status="draft",
            created_by=created_by,
        )
        self._db.add(row)
        self._db.flush()
        return row

    def add_template(
        self,
        *,
        campaign_id: UUID,
        variant: str,
        template_key: str,
        body: str,
        approved_by: UUID,
        now: datetime | None = None,
    ) -> CampaignTemplate:
        """Store human-approved template text; never generate it from a model."""

        self.campaign(campaign_id)
        if variant not in ("A", "B") or not body.strip() or not template_key.strip():
            raise OutreachError("template needs A/B, a key and text")
        row = CampaignTemplate(
            tenant_id=self._tenant_id,
            campaign_id=campaign_id,
            variant=variant,
            template_key=template_key.strip(),
            body=body.strip(),
            approved_by=approved_by,
            approved_at=now or datetime.now(UTC),
        )
        self._db.add(row)
        self._db.flush()
        self._audit.record(
            self._db,
            action="outreach.template_added",
            actor=Actor.user(approved_by),
            subject_type="campaign",
            subject_id=campaign_id,
            after={"variant": variant, "template": template_key.strip()},
        )
        return row

    def build_audience(
        self,
        campaign_id: UUID,
        members: Sequence[tuple[UUID, UUID]],
        *,
        purpose: str,
        consent_check: Callable[[UUID, str, str], bool] | None = None,
    ) -> tuple[int, int]:
        """Return (targeted, excluded); non-consented contacts are excluded."""

        campaign = self.campaign(campaign_id)
        check = consent_check or (
            lambda contact_id, channel, purpose: ConsentService().can_send(
                self._db,
                contact_id=contact_id,
                channel=channel,
                purpose=purpose,
                tenant_id=self._tenant_id,
            )
        )
        targeted = excluded = 0
        for contact_id, customer_id in members:
            allowed = check(contact_id, campaign.channel, purpose)
            row = CampaignAudience(
                tenant_id=self._tenant_id,
                campaign_id=campaign_id,
                contact_id=contact_id,
                customer_id=customer_id,
                status="targeted" if allowed else "excluded",
                reason_code=None if allowed else "no_valid_consent",
            )
            self._db.add(row)
            if allowed:
                targeted += 1
            else:
                excluded += 1
        self._db.flush()
        self._audit.record(
            self._db,
            action="outreach.audience_built",
            actor=Actor.system(),
            subject_type="campaign",
            subject_id=campaign_id,
            after={"targeted": targeted, "excluded": excluded},
        )
        return targeted, excluded

    def submit_campaign(self, campaign_id: UUID, *, requested_by: UUID) -> Campaign:
        """New-audience approval is LOCKED A1; nothing is sent here."""

        campaign = self.campaign(campaign_id)
        if campaign.status != "draft":
            raise OutreachError("only a draft campaign can be submitted")
        count = (
            self._db.execute(
                select(CampaignAudience).where(
                    CampaignAudience.tenant_id == self._tenant_id,
                    CampaignAudience.campaign_id == campaign_id,
                    CampaignAudience.status == "targeted",
                )
            )
            .scalars()
            .all()
        )
        if not count:
            raise OutreachError("an empty or fully excluded audience cannot be submitted")
        submission = self._approvals.submit(
            self._db,
            action_type="campaign.audience",
            subject_type="campaign",
            subject_id=campaign_id,
            proposed={
                "campaign_id": str(campaign_id),
                "channel": campaign.channel,
                "targeted": len(count),
            },
            requested_by=requested_by,
            value_paise=0,
            tenant_id=self._tenant_id,
        )
        campaign.approval_id = submission.approval.id if submission.approval else None
        campaign.status = "pending_approval"
        self._db.flush()
        return campaign

    def approve_campaign(self, campaign_id: UUID, *, approver: UUID) -> Campaign:
        campaign = self.campaign(campaign_id)
        if campaign.status != "pending_approval" or campaign.approval_id is None:
            raise OutreachError("no approval request for this campaign")
        approval = self._db.get(ApprovalRequest, campaign.approval_id)
        if approval is None or approval.status != "approved":
            raise OutreachError("audience approval is still pending")
        campaign.status = "approved"
        self._db.flush()
        self._audit.record(
            self._db,
            action="outreach.audience_approved",
            actor=Actor.user(approver),
            subject_type="campaign",
            subject_id=campaign_id,
            after={"approval_id": str(campaign.approval_id)},
        )
        return campaign

    def in_envelope(self, campaign_id: UUID, contact_id: UUID) -> bool:
        """A send would only be allowed here: approved campaign + targeted contact."""

        campaign = self.campaign(campaign_id)
        if campaign.status != "approved":
            return False
        row = (
            self._db.execute(
                select(CampaignAudience).where(
                    CampaignAudience.tenant_id == self._tenant_id,
                    CampaignAudience.campaign_id == campaign_id,
                    CampaignAudience.contact_id == contact_id,
                    CampaignAudience.status == "targeted",
                )
            )
            .scalars()
            .first()
        )
        return row is not None


__all__ = ["OutreachConfigError", "OutreachError", "OutreachService", "variant_for"]
