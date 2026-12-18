"""Ads lifecycle: A1 campaign approval, hard spend caps, owner-only budgets.

Every action is recorded against the mock adapter; no real ad platform is
contacted. Spend caps are integer paise with a currency code, and a budget
increase is an A0 LOCKED owner action that this service only records after a
person supplies their identity and role.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from travelos.ads.adapters import AdAction, AdsAdapter, ads_adapter
from travelos.ads.attribution import assign_variant, attribution_key, validate_variants
from travelos.ads.models import (
    AdAbTest,
    AdBudgetChange,
    AdCampaign,
    AdConversion,
    AdCreative,
    AdSpend,
)
from travelos.approval.models import ApprovalRequest
from travelos.approval.service import ApprovalService
from travelos.booking.models import Booking
from travelos.core.audit import Actor, AuditWriter
from travelos.core.clock import Clock, SystemClock
from travelos.core.db import DEFAULT_TENANT_ID
from travelos.core.models import HumanTask
from travelos.inquiry.attribution import LeadAttribution
from travelos.inquiry.models import Inquiry
from travelos.inquiry.models import LeadAttribution as LeadAttributionRow
from travelos.quotes.records import QuoteRecord

_PLATFORMS = frozenset({"google", "meta"})
_KINDS = frozenset({"text", "image_ref"})
_BUDGET_TASK = "ads.budget_increase"


class AdsError(RuntimeError):
    """Base class for expected ads failures."""


class AdsStateError(AdsError):
    """The campaign or change is in the wrong state."""


class AdSpendCapExceeded(AdsError):
    """A spend would cross an owner-supplied hard cap."""


@dataclass(frozen=True, slots=True)
class CreativeIn:
    kind: str
    copy: str = ""
    asset_ref: str | None = None


class AdsService:
    def __init__(
        self,
        db: Session,
        *,
        tenant_id: UUID = DEFAULT_TENANT_ID,
        audit: AuditWriter | None = None,
        approvals: ApprovalService | None = None,
        clock: Clock | None = None,
        adapter: AdsAdapter | None = None,
    ) -> None:
        self._db = db
        self._tenant_id = tenant_id
        self._audit = audit or AuditWriter()
        self._approvals = approvals or ApprovalService()
        self._clock = clock or SystemClock()
        # No owner config means no usable adapter. Tests inject the mock.
        self._adapter = adapter if adapter is not None else ads_adapter(False)

    def _campaign(self, campaign_id: UUID) -> AdCampaign:
        campaign = self._db.execute(
            select(AdCampaign).where(
                AdCampaign.id == campaign_id, AdCampaign.tenant_id == self._tenant_id
            )
        ).scalar_one_or_none()
        if campaign is None:
            raise AdsStateError("campaign_not_found")
        return campaign

    def create_campaign(
        self,
        *,
        platform: str,
        name: str,
        objective: str,
        daily_cap_paise: int,
        monthly_cap_paise: int,
        currency: str,
        creatives: Sequence[CreativeIn],
        created_by: UUID,
        absolute_daily_cap_paise: int,
    ) -> AdCampaign:
        """Create an A1-gated draft with human-supplied copy and hard caps."""

        if platform not in _PLATFORMS or not name.strip() or not objective.strip():
            raise AdsError("a campaign needs a supported platform, name and objective")
        if len(currency) != 3 or not currency.isalpha():
            raise AdsError("currency must be a three-letter code")
        if daily_cap_paise < 1 or monthly_cap_paise < daily_cap_paise:
            raise AdsError("invalid spend caps")
        if absolute_daily_cap_paise < 1 or daily_cap_paise > absolute_daily_cap_paise:
            raise AdSpendCapExceeded("daily_cap_above_owner_ceiling")
        if not creatives or any(item.kind not in _KINDS for item in creatives):
            raise AdsError("at least one supported creative is required")
        if any(item.kind == "text" and not item.copy.strip() for item in creatives):
            raise AdsError("text creative copy is required")
        if any(
            item.kind == "image_ref" and (item.asset_ref is None or not item.asset_ref.strip())
            for item in creatives
        ):
            raise AdsError("image creative needs a licensed asset reference")

        submission = self._approvals.submit(
            self._db,
            action_type="ads.campaign_edit",
            subject_type="ad_campaign",
            proposed={
                "platform": platform,
                "name": name.strip(),
                "objective": objective.strip(),
                "daily_cap_paise": daily_cap_paise,
                "monthly_cap_paise": monthly_cap_paise,
                "currency": currency,
                "creatives": [item.kind for item in creatives],
            },
            requested_by=created_by,
            value_paise=0,
            tenant_id=self._tenant_id,
        )
        campaign = AdCampaign(
            tenant_id=self._tenant_id,
            platform=platform,
            name=name.strip()[:200],
            objective=objective.strip()[:80],
            status="pending_approval",
            daily_cap_paise=daily_cap_paise,
            monthly_cap_paise=monthly_cap_paise,
            currency=currency,
            approval_id=submission.approval.id if submission.approval is not None else None,
            created_by=created_by,
        )
        self._db.add(campaign)
        self._db.flush()
        for item in creatives:
            self._db.add(
                AdCreative(
                    tenant_id=self._tenant_id,
                    campaign_id=campaign.id,
                    kind=item.kind,
                    copy=item.copy.strip() or None,
                    asset_ref=item.asset_ref.strip() if item.asset_ref else None,
                    created_by=created_by,
                )
            )
        self._db.flush()
        self._audit.record(
            self._db,
            action="ads.campaign_drafted",
            actor=Actor.user(created_by),
            subject_type="ad_campaign",
            subject_id=campaign.id,
            after={
                "platform": platform,
                "daily_cap_paise": daily_cap_paise,
                "monthly_cap_paise": monthly_cap_paise,
            },
        )
        self._db.flush()
        return campaign

    def activate_campaign(self, campaign_id: UUID, *, actor_id: UUID) -> AdCampaign:
        campaign = self._campaign(campaign_id)
        if campaign.status != "pending_approval" or campaign.approval_id is None:
            raise AdsStateError("approval_required")
        approval = self._db.get(ApprovalRequest, campaign.approval_id)
        if approval is None or approval.status != "approved" or approval.final != approval.proposed:
            raise AdsStateError("approval_required")
        external_ref = self._adapter.apply(
            AdAction(
                action="campaign_create",
                campaign_ref=str(campaign.id),
                external_ref=campaign.external_ref or str(campaign.id),
                paise=campaign.daily_cap_paise,
                currency=campaign.currency,
                idempotency_key=f"ads-campaign-{campaign.id}",
            )
        )
        campaign.status = "active"
        campaign.external_ref = external_ref
        self._db.flush()
        self._audit.record(
            self._db,
            action="ads.campaign_activated",
            actor=Actor.user(actor_id),
            subject_type="ad_campaign",
            subject_id=campaign.id,
            after={"adapter": self._adapter.name},
        )
        self._db.flush()
        return campaign

    def record_spend(
        self,
        campaign_id: UUID,
        *,
        amount_paise: int,
        currency: str,
        external_ref: str,
        occurred_at: datetime,
    ) -> AdSpend:
        """Record an idempotent spend event, refusing anything above a hard cap."""

        campaign = self._campaign(campaign_id)
        if campaign.status not in {"active", "paused"}:
            raise AdsStateError("campaign_not_active")
        if amount_paise < 0:
            raise ValueError("amount_paise cannot be negative")
        if currency != campaign.currency or not external_ref.strip():
            raise ValueError("currency or external reference is invalid")
        existing = self._db.execute(
            select(AdSpend).where(
                AdSpend.tenant_id == self._tenant_id,
                AdSpend.campaign_id == campaign.id,
                AdSpend.external_ref == external_ref,
            )
        ).scalar_one_or_none()
        if existing is not None:
            return existing

        instant = occurred_at.astimezone(UTC)
        day_start = instant.replace(hour=0, minute=0, second=0, microsecond=0)
        month_start = day_start.replace(day=1)
        for label, since, cap in (
            ("daily_cap", day_start, campaign.daily_cap_paise),
            ("monthly_cap", month_start, campaign.monthly_cap_paise),
        ):
            spent = int(
                self._db.execute(
                    select(func.coalesce(func.sum(AdSpend.amount_paise), 0)).where(
                        AdSpend.tenant_id == self._tenant_id,
                        AdSpend.campaign_id == campaign.id,
                        AdSpend.occurred_at >= since,
                    )
                ).scalar_one()
            )
            if spent + amount_paise > cap:
                raise AdSpendCapExceeded(label)
        row = AdSpend(
            tenant_id=self._tenant_id,
            campaign_id=campaign.id,
            amount_paise=amount_paise,
            currency=currency,
            external_ref=external_ref,
            occurred_at=instant,
        )
        self._db.add(row)
        self._db.flush()
        self._audit.record(
            self._db,
            action="ads.spend_recorded",
            actor=Actor.system(),
            subject_type="ad_campaign",
            subject_id=campaign.id,
            after={"amount_paise": amount_paise, "currency": currency},
        )
        self._db.flush()
        return row

    def request_budget_increase(
        self, campaign_id: UUID, proposed_paise: int, requested_by: UUID
    ) -> AdBudgetChange:
        """Prepare an owner task only; A0 means the system never increases a budget."""

        campaign = self._campaign(campaign_id)
        if proposed_paise <= campaign.daily_cap_paise:
            raise AdsStateError("budget_must_increase")
        change = AdBudgetChange(
            tenant_id=self._tenant_id,
            campaign_id=campaign.id,
            previous_paise=campaign.daily_cap_paise,
            proposed_paise=proposed_paise,
            currency=campaign.currency,
            status="pending",
            requested_by=requested_by,
        )
        self._db.add(change)
        self._db.flush()
        self._db.add(
            HumanTask(
                tenant_id=self._tenant_id,
                task_type=_BUDGET_TASK,
                subject_type="ad_budget_change",
                subject_id=change.id,
                title="Owner approval required for an ad budget increase",
                assignee_role="owner",
                priority="high",
            )
        )
        self._db.flush()
        self._audit.record(
            self._db,
            action="ads.budget_increase_requested",
            actor=Actor.user(requested_by),
            subject_type="ad_budget_change",
            subject_id=change.id,
            after={"proposed_paise": proposed_paise},
        )
        self._db.flush()
        return change

    def apply_budget_increase(
        self,
        change_id: UUID,
        *,
        owner_id: UUID,
        owner_role: str,
        max_daily_cap_paise: int,
    ) -> AdBudgetChange:
        """Record a human owner's decision; never call an ads adapter here."""

        if owner_role != "owner":
            raise AdsStateError("owner_only")
        change = self._db.execute(
            select(AdBudgetChange).where(
                AdBudgetChange.id == change_id, AdBudgetChange.tenant_id == self._tenant_id
            )
        ).scalar_one_or_none()
        if change is None or change.status != "pending":
            raise AdsStateError("change_not_pending")
        if max_daily_cap_paise < 1 or change.proposed_paise > max_daily_cap_paise:
            raise AdSpendCapExceeded("daily_cap_above_owner_ceiling")
        campaign = self._campaign(change.campaign_id)
        if change.currency != campaign.currency:
            raise AdsStateError("currency_mismatch")
        if campaign.monthly_cap_paise < change.proposed_paise:
            raise AdSpendCapExceeded("monthly_cap_below_daily_cap")
        change.status = "applied"
        change.owner_id = owner_id
        change.owner_at = self._clock.now()
        campaign.daily_cap_paise = change.proposed_paise
        self._db.flush()
        self._audit.record(
            self._db,
            action="ads.budget_increase_recorded",
            actor=Actor.user(owner_id),
            subject_type="ad_budget_change",
            subject_id=change.id,
            after={"proposed_paise": change.proposed_paise},
        )
        self._db.flush()
        return change

    def detect_anomaly(
        self,
        campaign_id: UUID,
        *,
        now: datetime,
        daily_spend_paise: int,
        impressions: int,
        clicks: int,
        max_daily_spend_paise: int,
        min_clicks_per_mille: int,
    ) -> tuple[str, ...]:
        """Owner-supplied thresholds; the only autonomous action is PAUSE."""

        if max_daily_spend_paise < 1 or min_clicks_per_mille < 0:
            raise ValueError("invalid anomaly thresholds")
        if impressions < 0 or clicks < 0:
            raise ValueError("metrics cannot be negative")
        campaign = self._campaign(campaign_id)
        if campaign.status != "active":
            return ()
        reasons: list[str] = []
        if daily_spend_paise > max_daily_spend_paise:
            reasons.append("spend_spike")
        if impressions > 0 and clicks * 1_000 < min_clicks_per_mille * impressions:
            reasons.append("ctr_drop")
        if not reasons:
            return ()
        self._adapter.apply(
            AdAction(
                action="pause",
                campaign_ref=str(campaign.id),
                external_ref=campaign.external_ref or str(campaign.id),
                paise=None,
                currency=None,
                idempotency_key=f"ads-pause-{campaign.id}-{now.date().isoformat()}",
            )
        )
        campaign.status = "paused"
        self._db.flush()
        self._audit.record(
            self._db,
            action="ads.auto_pause",
            actor=Actor.system(),
            subject_type="ad_campaign",
            subject_id=campaign.id,
            after={"reasons": reasons},
        )
        self._db.flush()
        return tuple(reasons)

    # -- A/B tests and offline conversions --------------------------------

    def create_ab_test(
        self,
        campaign_id: UUID,
        *,
        name: str,
        variants: Sequence[str],
        created_by: UUID,
    ) -> AdAbTest:
        campaign = self._campaign(campaign_id)
        if campaign.status != "active" or not name.strip():
            raise AdsStateError("campaign_not_active")
        cleaned = validate_variants(variants)
        submission = self._approvals.submit(
            self._db,
            action_type="ads.campaign_edit",
            subject_type="ad_ab_test",
            proposed={
                "campaign_id": str(campaign.id),
                "name": name.strip()[:200],
                "variants": list(cleaned),
            },
            requested_by=created_by,
            value_paise=0,
            tenant_id=self._tenant_id,
        )
        test = AdAbTest(
            tenant_id=self._tenant_id,
            campaign_id=campaign.id,
            name=name.strip()[:200],
            variants=list(cleaned),
            status="pending_approval",
            approval_id=submission.approval.id if submission.approval is not None else None,
            created_by=created_by,
        )
        self._db.add(test)
        self._db.flush()
        self._audit.record(
            self._db,
            action="ads.ab_test_created",
            actor=Actor.user(created_by),
            subject_type="ad_ab_test",
            subject_id=test.id,
            after={"variants": list(cleaned)},
        )
        self._db.flush()
        return test

    def start_ab_test(self, test_id: UUID, *, actor_id: UUID) -> AdAbTest:
        test = self._db.execute(
            select(AdAbTest).where(AdAbTest.id == test_id, AdAbTest.tenant_id == self._tenant_id)
        ).scalar_one_or_none()
        if test is None or test.status != "pending_approval" or test.approval_id is None:
            raise AdsStateError("approval_required")
        approval = self._db.get(ApprovalRequest, test.approval_id)
        if approval is None or approval.status != "approved" or approval.final != approval.proposed:
            raise AdsStateError("approval_required")
        test.status = "running"
        self._db.flush()
        self._audit.record(
            self._db,
            action="ads.ab_test_started",
            actor=Actor.user(actor_id),
            subject_type="ad_ab_test",
            subject_id=test.id,
        )
        self._db.flush()
        return test

    def assign_variant(self, test_id: UUID, subject_id: UUID) -> str:
        test = self._db.execute(
            select(AdAbTest).where(AdAbTest.id == test_id, AdAbTest.tenant_id == self._tenant_id)
        ).scalar_one_or_none()
        if test is None or test.status != "running":
            raise AdsStateError("ab_test_not_running")
        return assign_variant(test.id, subject_id, test.variants)

    def record_conversion(
        self,
        booking_id: UUID,
        campaign_id: UUID,
        *,
        created_by: UUID,
        now: datetime,
    ) -> AdConversion:
        """Attribute one confirmed booking using stored lead-attribution facts."""

        booking = self._db.execute(
            select(Booking).where(Booking.id == booking_id, Booking.tenant_id == self._tenant_id)
        ).scalar_one_or_none()
        if booking is None or booking.state != "CONFIRMED":
            raise AdsStateError("booking_not_confirmed")
        campaign = self._campaign(campaign_id)
        if campaign.status not in {"active", "paused"}:
            raise AdsStateError("campaign_not_active")
        if booking.currency != campaign.currency:
            raise AdsStateError("currency_mismatch")
        existing = self._db.execute(
            select(AdConversion).where(
                AdConversion.tenant_id == self._tenant_id,
                AdConversion.booking_id == booking.id,
            )
        ).scalar_one_or_none()
        if existing is not None:
            return existing

        attribution: LeadAttribution | None = None
        quote = self._db.execute(
            select(QuoteRecord).where(
                QuoteRecord.id == booking.quote_id, QuoteRecord.tenant_id == self._tenant_id
            )
        ).scalar_one_or_none()
        if quote is not None and quote.inquiry_id is not None:
            inquiry = self._db.get(Inquiry, quote.inquiry_id)
            if inquiry is not None and inquiry.tenant_id == self._tenant_id:
                row = self._db.execute(
                    select(LeadAttributionRow).where(
                        LeadAttributionRow.tenant_id == self._tenant_id,
                        LeadAttributionRow.inquiry_id == inquiry.id,
                    )
                ).scalar_one_or_none()
                if row is not None:
                    attribution = LeadAttribution(
                        utm_source=row.utm_source,
                        utm_medium=row.utm_medium,
                        utm_campaign=row.utm_campaign,
                        referrer=row.referrer,
                        referral_code=row.referral_code,
                    )
        facts = attribution or LeadAttribution()
        conversion = AdConversion(
            tenant_id=self._tenant_id,
            campaign_id=campaign.id,
            booking_id=booking.id,
            value_paise=booking.total_paise,
            currency=booking.currency,
            attribution_key=attribution_key(
                campaign_id=campaign.id,
                booking_id=booking.id,
                utm_source=facts.utm_source,
                utm_medium=facts.utm_medium,
                utm_campaign=facts.utm_campaign,
                referrer=facts.referrer,
                referral_code=facts.referral_code,
            ),
            status="pending",
            created_by=created_by,
        )
        self._db.add(conversion)
        self._db.flush()
        self._audit.record(
            self._db,
            action="ads.conversion_recorded",
            actor=Actor.user(created_by),
            subject_type="ad_conversion",
            subject_id=conversion.id,
            after={"value_paise": conversion.value_paise, "currency": conversion.currency},
        )
        self._db.flush()
        return conversion

    def upload_conversions(self, *, now: datetime, limit: int = 50) -> int:
        """Upload pending conversions through the mock; no real platform call."""

        if limit < 1:
            raise ValueError("limit must be positive")
        pending = list(
            self._db.execute(
                select(AdConversion)
                .where(
                    AdConversion.tenant_id == self._tenant_id,
                    AdConversion.status == "pending",
                )
                .order_by(AdConversion.created_at)
                .limit(limit)
            ).scalars()
        )
        uploaded = 0
        for conversion in pending:
            external_ref = self._adapter.apply(
                AdAction(
                    action="conversion_upload",
                    campaign_ref=str(conversion.campaign_id),
                    external_ref=str(conversion.booking_id),
                    paise=conversion.value_paise,
                    currency=conversion.currency,
                    idempotency_key=f"ads-conversion-{conversion.id}",
                )
            )
            conversion.status = "uploaded"
            conversion.external_ref = external_ref
            conversion.uploaded_at = now
            uploaded += 1
            self._audit.record(
                self._db,
                action="ads.conversion_uploaded",
                actor=Actor.system(),
                subject_type="ad_conversion",
                subject_id=conversion.id,
                after={"external_ref": external_ref},
            )
        self._db.flush()
        return uploaded


__all__ = [
    "AdSpendCapExceeded",
    "AdsError",
    "AdsService",
    "AdsStateError",
    "CreativeIn",
]
