"""Consent-gated testimonials, referrals and rewards (task 024a).

No payout, publishing or outbound message happens here: every state change is a
preparation step behind the owner-approved approval matrix.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from travelos.approval.models import ApprovalRequest
from travelos.approval.service import ApprovalService
from travelos.booking.models import Booking
from travelos.core.audit import Actor, AuditWriter
from travelos.core.db import DEFAULT_TENANT_ID
from travelos.crm.consent import ConsentService
from travelos.inquiry.models import MessageDraft
from travelos.postsales.compliance import SendEligibility, check_eligibility
from travelos.postsales.models import FeedbackRequest, ReferralCode, RewardLedger, Testimonial

_CHANNELS = frozenset({"whatsapp", "email", "sms", "phone", "web_form"})


class PostSalesError(Exception):
    """Base class for expected post-sales failures."""


class PostSalesConfigError(PostSalesError):
    """Owner config (reward value, review link) is missing."""


class PostSalesService:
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

    def request_feedback(
        self, *, booking_id: UUID, channel: str, requested_by: UUID
    ) -> FeedbackRequest:
        """Record a review request; a real review link and send are owner-owned."""

        if channel not in _CHANNELS:
            raise PostSalesError("unsupported feedback channel")
        booking = (
            self._db.execute(
                select(Booking).where(
                    Booking.id == booking_id, Booking.tenant_id == self._tenant_id
                )
            )
            .scalars()
            .first()
        )
        if booking is None:
            raise PostSalesError("booking_not_found")
        row = FeedbackRequest(
            tenant_id=self._tenant_id,
            booking_id=booking_id,
            channel=channel,
            status="pending",
            requested_by=requested_by,
        )
        self._db.add(row)
        self._db.flush()
        self._audit.record(
            self._db,
            action="postsales.feedback_requested",
            actor=Actor.user(requested_by),
            subject_type="booking",
            subject_id=booking_id,
            after={"channel": channel},
        )
        return row

    def add_testimonial(
        self, *, customer_id: UUID, body: str, consent_ref: str, created_by: UUID
    ) -> Testimonial:
        """A testimonial without a consent reference is refused (also by DB)."""

        if not body.strip() or not consent_ref.strip():
            raise PostSalesError("a testimonial needs text and a consent reference")
        row = Testimonial(
            tenant_id=self._tenant_id,
            customer_id=customer_id,
            body=body.strip(),
            consent_ref=consent_ref.strip(),
            status="draft",
            created_by=created_by,
        )
        self._db.add(row)
        self._db.flush()
        self._audit.record(
            self._db,
            action="postsales.testimonial_captured",
            actor=Actor.user(created_by),
            subject_type="testimonial",
            subject_id=row.id,
            after={"consent_present": True},
        )
        return row

    def submit_testimonial(self, testimonial_id: UUID, *, requested_by: UUID) -> Testimonial:
        row = (
            self._db.execute(
                select(Testimonial).where(
                    Testimonial.id == testimonial_id,
                    Testimonial.tenant_id == self._tenant_id,
                )
            )
            .scalars()
            .first()
        )
        if row is None:
            raise PostSalesError("testimonial_not_found")
        if row.status != "draft":
            raise PostSalesError("only a draft testimonial can be submitted")
        submission = self._approvals.submit(
            self._db,
            action_type="marketing.publish_testimonial",
            subject_type="testimonial",
            subject_id=row.id,
            proposed={"testimonial_id": str(row.id), "consent_ref": row.consent_ref},
            requested_by=requested_by,
            value_paise=0,
            tenant_id=self._tenant_id,
        )
        row.approval_id = submission.approval.id if submission.approval else None
        row.status = "pending_approval"
        self._db.flush()
        self._audit.record(
            self._db,
            action="postsales.testimonial_submitted",
            actor=Actor.user(requested_by),
            subject_type="testimonial",
            subject_id=row.id,
            after={"status": row.status},
        )
        return row

    def publish_testimonial(self, testimonial_id: UUID, *, publisher: UUID) -> Testimonial:
        """Publishing is LOCKED A1: only a human after an approved request."""

        row = (
            self._db.execute(
                select(Testimonial).where(
                    Testimonial.id == testimonial_id,
                    Testimonial.tenant_id == self._tenant_id,
                )
            )
            .scalars()
            .first()
        )
        if row is None:
            raise PostSalesError("testimonial_not_found")
        if row.status != "pending_approval" or row.approval_id is None:
            raise PostSalesError("no approved publish request for this testimonial")
        approval = self._db.get(ApprovalRequest, row.approval_id)
        if approval is None or approval.status != "approved":
            raise PostSalesError("publishing needs an approved request")
        row.status = "published"
        self._db.flush()
        self._audit.record(
            self._db,
            action="postsales.testimonial_published",
            actor=Actor.user(publisher),
            subject_type="testimonial",
            subject_id=row.id,
            after={"approval_id": str(row.approval_id)},
        )
        return row

    def create_referral_code(
        self, *, customer_id: UUID, code: str, created_by: UUID
    ) -> ReferralCode:
        if len(code.strip()) < 4:
            raise PostSalesError("referral code must be at least 4 characters")
        duplicate = (
            self._db.execute(
                select(ReferralCode).where(
                    ReferralCode.tenant_id == self._tenant_id, ReferralCode.code == code.strip()
                )
            )
            .scalars()
            .first()
        )
        if duplicate is not None:
            raise PostSalesError("referral code already exists")
        row = ReferralCode(
            tenant_id=self._tenant_id,
            customer_id=customer_id,
            code=code.strip(),
            status="active",
            created_by=created_by,
        )
        self._db.add(row)
        self._db.flush()
        return row

    def request_reward(
        self,
        *,
        referral_code_id: UUID,
        amount_paise: int | None,
        currency: str,
        reason_code: str,
        requested_by: UUID,
    ) -> RewardLedger:
        """Record an approval-gated reward; the system never pays it."""

        if amount_paise is None:
            raise PostSalesConfigError("NEEDS_CONFIG: no owner-approved reward amount")
        if isinstance(amount_paise, bool) or not isinstance(amount_paise, int) or amount_paise <= 0:
            raise PostSalesError("reward amount must be positive integer paise")
        if currency != "INR" or not reason_code.strip():
            raise PostSalesError("reward needs INR currency and a reason code")
        code = (
            self._db.execute(
                select(ReferralCode).where(
                    ReferralCode.id == referral_code_id,
                    ReferralCode.tenant_id == self._tenant_id,
                    ReferralCode.status == "active",
                )
            )
            .scalars()
            .first()
        )
        if code is None:
            raise PostSalesError("referral_code_not_found")
        submission = self._approvals.submit(
            self._db,
            action_type="postsales.referral_reward",
            subject_type="referral_code",
            subject_id=code.id,
            proposed={"code_id": str(code.id), "amount_paise": amount_paise, "currency": currency},
            requested_by=requested_by,
            value_paise=amount_paise,
            tenant_id=self._tenant_id,
        )
        row = RewardLedger(
            tenant_id=self._tenant_id,
            referral_code_id=code.id,
            reason_code=reason_code.strip(),
            amount_paise=amount_paise,
            currency=currency,
            status="requested",
            approval_id=submission.approval.id if submission.approval else None,
            requested_by=requested_by,
        )
        self._db.add(row)
        self._db.flush()
        self._audit.record(
            self._db,
            action="postsales.reward_requested",
            actor=Actor.user(requested_by),
            subject_type="referral_code",
            subject_id=code.id,
            after={"amount_paise": amount_paise, "currency": currency},
        )
        return row

    def check_send_eligibility(
        self,
        *,
        contact_id: UUID,
        channel: str,
        purpose: str,
        now: datetime,
        sent_today: int,
        cap: int,
        start_hour: int = 9,
        end_hour: int = 19,
        consent_check: Callable[[UUID, str, str], bool] | None = None,
    ) -> SendEligibility:
        """Check consent, frequency cap and send window before any draft."""

        if channel not in _CHANNELS:
            return SendEligibility(False, ("unsupported_channel",))
        check = consent_check or (
            lambda cid, ch, purpose: ConsentService().can_send(
                self._db,
                contact_id=cid,
                channel=ch,
                purpose=purpose,
                tenant_id=self._tenant_id,
            )
        )
        return check_eligibility(
            consent_allowed=check(contact_id, channel, purpose),
            sent_today=sent_today,
            cap=cap,
            now=now,
            start_hour=start_hour,
            end_hour=end_hour,
        )

    def request_review(
        self,
        *,
        booking_id: UUID,
        contact_id: UUID,
        channel: str,
        requested_by: UUID,
        now: datetime,
        sent_today: int,
        cap: int,
        consent_check: Callable[[UUID, str, str], bool] | None = None,
    ) -> FeedbackRequest:
        """Open a postsales.review_request approval; never send the request."""

        eligibility = self.check_send_eligibility(
            contact_id=contact_id,
            channel=channel,
            purpose="marketing",
            now=now,
            sent_today=sent_today,
            cap=cap,
            consent_check=consent_check,
        )
        if not eligibility.allowed:
            raise PostSalesError("ineligible:" + ",".join(eligibility.reasons))
        booking = (
            self._db.execute(
                select(Booking).where(
                    Booking.id == booking_id, Booking.tenant_id == self._tenant_id
                )
            )
            .scalars()
            .first()
        )
        if booking is None:
            raise PostSalesError("booking_not_found")
        submission = self._approvals.submit(
            self._db,
            action_type="postsales.review_request",
            subject_type="booking",
            subject_id=booking_id,
            proposed={"booking_id": str(booking_id), "channel": channel},
            requested_by=requested_by,
            value_paise=0,
            tenant_id=self._tenant_id,
        )
        row = FeedbackRequest(
            tenant_id=self._tenant_id,
            booking_id=booking_id,
            channel=channel,
            status="pending_approval",
            requested_by=requested_by,
        )
        row.approval_id = submission.approval.id if submission.approval else None
        self._db.add(row)
        self._db.flush()
        self._audit.record(
            self._db,
            action="postsales.review_requested",
            actor=Actor.user(requested_by),
            subject_type="booking",
            subject_id=booking_id,
            after={"channel": channel, "eligible": True},
        )
        return row

    def create_occasion_draft(
        self,
        *,
        inquiry_id: UUID,
        contact_id: UUID,
        channel: str,
        body: str,
        requested_by: UUID,
        now: datetime,
        sent_today: int,
        cap: int,
        consent_check: Callable[[UUID, str, str], bool] | None = None,
    ) -> MessageDraft:
        """Create an occasion draft behind approval; consent/cap/window first."""

        if not body.strip():
            raise PostSalesError("an occasion draft must not be blank")
        eligibility = self.check_send_eligibility(
            contact_id=contact_id,
            channel=channel,
            purpose="marketing",
            now=now,
            sent_today=sent_today,
            cap=cap,
            consent_check=consent_check,
        )
        if not eligibility.allowed:
            raise PostSalesError("ineligible:" + ",".join(eligibility.reasons))
        submission = self._approvals.submit(
            self._db,
            action_type="postsales.occasion_message",
            subject_type="inquiry",
            subject_id=inquiry_id,
            proposed={"inquiry_id": str(inquiry_id), "channel": channel, "body": body.strip()},
            requested_by=requested_by,
            value_paise=0,
            tenant_id=self._tenant_id,
        )
        draft = MessageDraft(
            tenant_id=self._tenant_id,
            inquiry_id=inquiry_id,
            contact_id=contact_id,
            channel=channel,
            body=body.strip(),
            kind="acknowledgement",
            template_key="occasion_synthetic",
            status="draft",
            approval_id=submission.approval.id if submission.approval else None,
            created_by=requested_by,
        )
        self._db.add(draft)
        self._db.flush()
        self._audit.record(
            self._db,
            action="postsales.occasion_drafted",
            actor=Actor.user(requested_by),
            subject_type="inquiry",
            subject_id=inquiry_id,
            after={"channel": channel, "eligible": True},
        )
        return draft


__all__ = [
    "PostSalesConfigError",
    "PostSalesError",
    "PostSalesService",
]
