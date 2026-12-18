"""Deterministic read models over operational tables; never mutates state."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from travelos.ads.models import AdCampaign, AdConversion, AdSpend
from travelos.analytics.digests import (
    build_digest,
    build_recommendations,
    render_digest,
)
from travelos.analytics.metrics import basis_points, cac_paise, first_response_seconds
from travelos.analytics.models import AnalyticsDigest, AnalyticsRecommendation
from travelos.approval.models import ApprovalRequest
from travelos.approval.service import ApprovalService
from travelos.billing.models import LedgerEntry
from travelos.booking.models import Booking
from travelos.channels.models import Message
from travelos.core.audit import Actor, AuditWriter
from travelos.core.clock import Clock, SystemClock
from travelos.core.db import DEFAULT_TENANT_ID
from travelos.crm.consent import ConsentService
from travelos.crm.models import Contact
from travelos.inquiry.models import Inquiry, LeadAttribution, MessageDraft, RequirementRow
from travelos.payments.models import PaymentSchedule
from travelos.quotes.records import QuoteRecord


class AnalyticsService:
    def __init__(self, db: Session, *, tenant_id: UUID = DEFAULT_TENANT_ID) -> None:
        self._db = db
        self._tenant_id = tenant_id

    def _sum(self, kind: str) -> int:
        value = self._db.execute(
            select(func.coalesce(func.sum(LedgerEntry.amount_paise), 0)).where(
                LedgerEntry.tenant_id == self._tenant_id, LedgerEntry.kind == kind
            )
        ).scalar_one()
        return int(value)

    def summary(self, *, include_margins: bool) -> dict[str, object]:
        revenue = self._sum("customer_receipt")
        margin = self._sum("margin")
        product: dict[str, dict[str, int]] = defaultdict(
            lambda: {"revenue_paise": 0, "margin_paise": 0}
        )
        for row in self._db.execute(
            select(LedgerEntry).where(LedgerEntry.tenant_id == self._tenant_id)
        ).scalars():
            if row.kind == "customer_receipt":
                product[row.source_type]["revenue_paise"] += row.amount_paise
            elif row.kind == "margin":
                product[row.source_type]["margin_paise"] += row.amount_paise

        product_mix: list[dict[str, object]] = []
        for source_type, values in sorted(product.items()):
            entry: dict[str, object] = {
                "source_type": source_type,
                "revenue_paise": values["revenue_paise"],
            }
            if include_margins:
                entry["margin_paise"] = values["margin_paise"]
            product_mix.append(entry)

        funnel: dict[tuple[str, str], int] = defaultdict(int)
        agents: dict[str, int] = defaultdict(int)
        inquiries = self._db.execute(
            select(Inquiry).where(Inquiry.tenant_id == self._tenant_id)
        ).scalars()
        for inquiry in inquiries:
            day = (inquiry.created_at or inquiry.updated_at).date().isoformat()
            funnel[(day, inquiry.state)] += 1
            if inquiry.assigned_user_id is not None:
                agents[str(inquiry.assigned_user_id)] += 1

        sources: dict[str, int] = defaultdict(int)
        for attribution in self._db.execute(
            select(LeadAttribution).where(LeadAttribution.tenant_id == self._tenant_id)
        ).scalars():
            sources[attribution.utm_source or "unattributed"] += 1

        destinations: dict[str, int] = defaultdict(int)
        for requirement in self._db.execute(
            select(RequirementRow).where(RequirementRow.tenant_id == self._tenant_id)
        ).scalars():
            names = requirement.data.get("destinations", [])
            if isinstance(names, list):
                for name in names:
                    if isinstance(name, str) and name.strip():
                        destinations[name.strip()] += 1

        campaign_rows: list[dict[str, object]] = []
        for campaign in self._db.execute(
            select(AdCampaign).where(AdCampaign.tenant_id == self._tenant_id)
        ).scalars():
            spend = int(
                self._db.execute(
                    select(func.coalesce(func.sum(AdSpend.amount_paise), 0)).where(
                        AdSpend.tenant_id == self._tenant_id, AdSpend.campaign_id == campaign.id
                    )
                ).scalar_one()
            )
            conversions = int(
                self._db.execute(
                    select(func.count(AdConversion.id)).where(
                        AdConversion.tenant_id == self._tenant_id,
                        AdConversion.campaign_id == campaign.id,
                    )
                ).scalar_one()
            )
            campaign_rows.append(
                {
                    "campaign_id": str(campaign.id),
                    "spend_paise": spend,
                    "conversions": conversions,
                    "cac_paise": cac_paise(spend, conversions),
                }
            )

        quote_inquiry = {
            quote.id: quote.inquiry_id
            for quote in self._db.execute(
                select(QuoteRecord).where(QuoteRecord.tenant_id == self._tenant_id)
            ).scalars()
            if quote.inquiry_id is not None
        }
        bookings_per_customer: dict[str, int] = defaultdict(int)
        for booking in self._db.execute(
            select(Booking).where(Booking.tenant_id == self._tenant_id)
        ).scalars():
            inquiry_id = quote_inquiry.get(booking.quote_id)
            if inquiry_id is None:
                continue
            booking_inquiry = self._db.get(Inquiry, inquiry_id)
            if booking_inquiry is not None and booking_inquiry.customer_id is not None:
                bookings_per_customer[str(booking_inquiry.customer_id)] += 1
        repeat = sum(1 for count in bookings_per_customer.values() if count >= 2)
        repeat_rate = basis_points(repeat, len(bookings_per_customer))

        payment_status: dict[str, int] = defaultdict(int)
        for status_row in self._db.execute(
            select(PaymentSchedule.status, func.count(PaymentSchedule.id))
            .where(PaymentSchedule.tenant_id == self._tenant_id)
            .group_by(PaymentSchedule.status)
        ).all():
            payment_status[str(status_row[0])] = int(status_row[1])

        first_inbound: dict[UUID, datetime] = {}
        response_seconds: dict[UUID, int] = {}
        for message in self._db.execute(
            select(Message)
            .where(Message.tenant_id == self._tenant_id)
            .order_by(Message.conversation_id, Message.occurred_at)
        ).scalars():
            if message.direction == "inbound" and message.conversation_id not in first_inbound:
                first_inbound[message.conversation_id] = message.occurred_at
            elif (
                message.direction == "outbound"
                and message.conversation_id in first_inbound
                and message.conversation_id not in response_seconds
            ):
                response_seconds[message.conversation_id] = first_response_seconds(
                    first_inbound[message.conversation_id], message.occurred_at
                )
        response_times = [
            {"conversation_id": str(key), "seconds": seconds}
            for key, seconds in sorted(response_seconds.items(), key=lambda item: str(item[0]))
        ]

        return {
            "revenue_paise": revenue,
            "margin_paise": margin if include_margins else None,
            "margin_bps": basis_points(margin, revenue) if include_margins else None,
            "product_mix": product_mix,
            "funnel": [
                {"day": day, "state": state, "count": count}
                for (day, state), count in sorted(funnel.items())
            ],
            "lead_sources": [
                {"source": source, "leads": count} for source, count in sorted(sources.items())
            ],
            "destinations": [
                {"name": name, "inquiries": count} for name, count in sorted(destinations.items())
            ],
            "campaign_roi": campaign_rows,
            "repeat_rate_bps": repeat_rate,
            "agent_performance": [
                {"user_id": key, "inquiries": count} for key, count in sorted(agents.items())
            ],
            "outstanding_payments": [
                {"status": key, "count": count} for key, count in sorted(payment_status.items())
            ],
            "response_times": response_times,
        }


class AnalyticsDigestService:
    """Builds traced digests and approval-gated recommendation proposals.

    No LLM writes a figure and nothing is auto-applied or sent: deliveries
    create an encrypted draft for a verified, consented contact.
    """

    def __init__(
        self,
        db: Session,
        *,
        tenant_id: UUID = DEFAULT_TENANT_ID,
        audit: AuditWriter | None = None,
        approvals: ApprovalService | None = None,
        clock: Clock | None = None,
    ) -> None:
        self._db = db
        self._tenant_id = tenant_id
        self._audit = audit or AuditWriter()
        self._approvals = approvals or ApprovalService()
        self._clock = clock or SystemClock()
        self._consents = ConsentService(audit=self._audit)

    def build_weekly_digest(self, *, now: datetime, created_by: UUID) -> AnalyticsDigest:
        summary = AnalyticsService(self._db, tenant_id=self._tenant_id).summary(
            include_margins=True
        )
        digest = build_digest(summary)
        body = render_digest(digest)
        row = AnalyticsDigest(
            tenant_id=self._tenant_id,
            period_start=now - timedelta(days=7),
            period_end=now,
            body=body,
            metric_count=sum(len(section.metrics) for section in digest.sections),
            created_by=created_by,
        )
        self._db.add(row)
        self._db.flush()
        self._audit.record(
            self._db,
            action="analytics.digest_built",
            actor=Actor.user(created_by),
            subject_type="analytics_digest",
            subject_id=row.id,
            after={"metric_count": row.metric_count},
        )
        self._db.flush()
        return row

    def deliver_digest(
        self, digest_id: UUID, *, contact_id: UUID, channel: str, purpose: str
    ) -> MessageDraft:
        if channel not in {"whatsapp", "email"} or purpose != "reminders":
            raise ValueError("unsupported digest channel or purpose")
        digest = self._db.execute(
            select(AnalyticsDigest).where(
                AnalyticsDigest.id == digest_id, AnalyticsDigest.tenant_id == self._tenant_id
            )
        ).scalar_one_or_none()
        if digest is None:
            raise ValueError("digest_not_found")
        contact = self._db.execute(
            select(Contact).where(Contact.id == contact_id, Contact.tenant_id == self._tenant_id)
        ).scalar_one_or_none()
        if contact is None or contact.channel != channel or not contact.verified:
            raise ValueError("contact is not verified for this channel")
        if not self._consents.can_send(
            self._db,
            contact_id=contact.id,
            channel=channel,
            purpose=purpose,
            tenant_id=self._tenant_id,
        ):
            raise ValueError("no_valid_consent")
        inquiry_id = self._db.execute(
            select(Inquiry.id).where(Inquiry.tenant_id == self._tenant_id).limit(1)
        ).scalar_one_or_none()
        if inquiry_id is None:
            raise ValueError("inquiry_required_for_draft")

        submission = self._approvals.submit(
            self._db,
            action_type="analytics.digest",
            subject_type="analytics_digest",
            subject_id=digest.id,
            proposed={"digest_id": str(digest.id), "channel": channel},
            requested_by=digest.created_by,
            value_paise=0,
            tenant_id=self._tenant_id,
        )
        draft = MessageDraft(
            tenant_id=self._tenant_id,
            inquiry_id=inquiry_id,
            conversation_id=None,
            contact_id=contact.id,
            approval_id=submission.approval.id if submission.approval is not None else None,
            channel=channel,
            body=digest.body,
            kind="digest",
            status="draft",
            created_by=digest.created_by,
        )
        self._db.add(draft)
        self._db.flush()
        self._audit.record(
            self._db,
            action="analytics.digest_queued",
            actor=Actor.user(digest.created_by) if digest.created_by else Actor.system(),
            subject_type="analytics_digest",
            subject_id=digest.id,
            after={"channel": channel, "draft_id": str(draft.id)},
        )
        self._db.flush()
        return draft

    def create_recommendations(
        self,
        *,
        now: datetime,
        min_margin_bps: int,
        min_repeat_bps: int,
        created_by: UUID,
    ) -> tuple[AnalyticsRecommendation, ...]:
        del now  # Kept for symmetry with scheduled jobs; no time-based policy here.
        summary = AnalyticsService(self._db, tenant_id=self._tenant_id).summary(
            include_margins=True
        )
        proposals = build_recommendations(
            summary,
            min_margin_bps=min_margin_bps,
            min_repeat_bps=min_repeat_bps,
        )
        created: list[AnalyticsRecommendation] = []
        for item in proposals:
            submission = self._approvals.submit(
                self._db,
                action_type="analytics.apply_recommendation",
                subject_type="analytics_recommendation",
                proposed=item.approval_proposed,
                requested_by=created_by,
                value_paise=0,
                tenant_id=self._tenant_id,
            )
            row = AnalyticsRecommendation(
                tenant_id=self._tenant_id,
                kind=item.kind,
                reason_codes=list(item.reason_codes),
                metric_refs=list(item.metric_refs),
                status="pending_approval",
                approval_id=submission.approval.id if submission.approval is not None else None,
                created_by=created_by,
            )
            self._db.add(row)
            self._db.flush()
            self._audit.record(
                self._db,
                action="analytics.recommendation_proposed",
                actor=Actor.user(created_by),
                subject_type="analytics_recommendation",
                subject_id=row.id,
                after={"kind": item.kind, "reason_codes": list(item.reason_codes)},
            )
            created.append(row)
        self._db.flush()
        return tuple(created)

    def apply_recommendation(
        self, recommendation_id: UUID, *, approver_id: UUID
    ) -> AnalyticsRecommendation:
        """Record a human decision; no budget, campaign or config is changed here."""

        row = self._db.execute(
            select(AnalyticsRecommendation).where(
                AnalyticsRecommendation.id == recommendation_id,
                AnalyticsRecommendation.tenant_id == self._tenant_id,
            )
        ).scalar_one_or_none()
        if row is None or row.status != "pending_approval" or row.approval_id is None:
            raise ValueError("approval_required")
        approval = self._db.get(ApprovalRequest, row.approval_id)
        if approval is None or approval.status != "approved" or approval.final != approval.proposed:
            raise ValueError("approval_required")
        row.status = "applied"
        row.applied_by = approver_id
        row.applied_at = self._clock.now()
        self._db.flush()
        self._audit.record(
            self._db,
            action="analytics.recommendation_applied",
            actor=Actor.user(approver_id),
            subject_type="analytics_recommendation",
            subject_id=row.id,
            after={"kind": row.kind},
        )
        self._db.flush()
        return row


__all__ = ["AnalyticsDigestService", "AnalyticsService"]
