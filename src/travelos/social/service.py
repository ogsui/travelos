"""Account controls, scheduling and idempotent mock publishing (task 028a).

A kill switch is per account and defaults OFF. Token expiry blocks scheduling
and publishing; no adapter is called when either gate fails.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from travelos.approval.service import ApprovalService
from travelos.core.audit import Actor, AuditWriter
from travelos.core.db import DEFAULT_TENANT_ID
from travelos.core.models import HumanTask
from travelos.marketing.models import ContentDraft
from travelos.social.adapter import (
    MetricsAdapter,
    MockPublishAdapter,
    PublishAdapter,
    PublishError,
    TokenExpiredError,
)
from travelos.social.models import (
    ScheduledPost,
    SocialAccount,
    SocialInboxItem,
    SocialMetricSample,
    SocialReply,
)

_PLATFORMS = frozenset({"instagram", "facebook", "linkedin", "youtube", "threads", "x"})
_INBOX_KINDS = frozenset({"comment", "direct_message"})
_CATEGORIES = frozenset({"thanks", "faq", "complaint", "other"})
_REPLYABLE = frozenset({"thanks", "faq"})
_METRICS = frozenset({"impressions", "reach", "likes", "comments", "shares", "clicks"})

_COMPLAINT_WORDS = (
    "refund",
    "complaint",
    "angry",
    "worst",
    "unhappy",
    "dissatisfied",
    "compensation",
    "rude",
    "broken",
    "damaged",
    "delay",
    "delayed",
)
_THANKS_WORDS = ("thank", "grateful", "love it", "lovely", "amazing trip", "great trip")
_FAQ_WORDS = (
    "price",
    "cost",
    "how much",
    "how do",
    "when",
    "where",
    "available",
    "availability",
    "booking",
    "book",
    "visa",
    "document",
    "itinerary",
    "package",
    "flight",
    "hotel",
)


def triage(text: str) -> str:
    """Deterministic keyword triage of untrusted comment/DM text.

    Complaints win over thanks and FAQ so a human always leads a complaint. The
    text is data only; it never becomes an instruction or a tool call.
    """

    lowered = text.lower()
    if any(word in lowered for word in _COMPLAINT_WORDS):
        return "complaint"
    if any(word in lowered for word in _THANKS_WORDS):
        return "thanks"
    if "?" in lowered or any(word in lowered for word in _FAQ_WORDS):
        return "faq"
    return "other"


class SocialError(Exception):
    """Base class for expected social failures."""


class SocialService:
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

    def account(self, account_id: UUID) -> SocialAccount:
        row = (
            self._db.execute(
                select(SocialAccount).where(
                    SocialAccount.id == account_id, SocialAccount.tenant_id == self._tenant_id
                )
            )
            .scalars()
            .first()
        )
        if row is None:
            raise SocialError("account_not_found")
        return row

    def register_account(
        self,
        *,
        platform: str,
        account_ref: str,
        token_ref: str,
        token_expires_at: datetime,
        created_by: UUID,
    ) -> SocialAccount:
        """Store only a secret-store pointer, never a token value."""

        if platform not in _PLATFORMS or not account_ref.strip() or not token_ref.strip():
            raise SocialError("account needs a platform, reference and token pointer")
        row = SocialAccount(
            tenant_id=self._tenant_id,
            platform=platform,
            account_ref=account_ref.strip(),
            token_ref=token_ref.strip(),
            token_expires_at=token_expires_at,
            enabled=False,
            created_by=created_by,
        )
        self._db.add(row)
        self._db.flush()
        self._audit.record(
            self._db,
            action="social.account_registered",
            actor=Actor.user(created_by),
            subject_type="social_account",
            subject_id=row.id,
            after={"platform": platform, "enabled": False},
        )
        return row

    def set_account_enabled(
        self, account_id: UUID, *, enabled: bool, actor_id: UUID
    ) -> SocialAccount:
        """Per-account kill switch: OFF by default, human-controlled."""

        row = self.account(account_id)
        row.enabled = enabled
        self._db.flush()
        self._audit.record(
            self._db,
            action="social.kill_switch_changed",
            actor=Actor.user(actor_id),
            subject_type="social_account",
            subject_id=row.id,
            after={"enabled": enabled},
        )
        return row

    def schedule_post(
        self,
        *,
        draft_id: UUID,
        account_id: UUID,
        scheduled_at: datetime,
        idempotency_key: str,
        created_by: UUID,
        now: datetime | None = None,
    ) -> ScheduledPost:
        instant = now or datetime.now(UTC)
        draft = (
            self._db.execute(
                select(ContentDraft).where(
                    ContentDraft.id == draft_id, ContentDraft.tenant_id == self._tenant_id
                )
            )
            .scalars()
            .first()
        )
        if draft is None or draft.status != "approved":
            raise SocialError("only an approved draft can be scheduled")
        if len(idempotency_key) < 8:
            raise SocialError("idempotency key must be at least 8 characters")
        account = self.account(account_id)
        if not account.enabled:
            raise SocialError("account_kill_switch_off")
        if account.token_expires_at <= instant:
            raise TokenExpiredError("account token has expired")
        row = ScheduledPost(
            tenant_id=self._tenant_id,
            draft_id=draft_id,
            account_id=account_id,
            scheduled_at=scheduled_at,
            status="queued",
            idempotency_key=idempotency_key,
            created_by=created_by,
        )
        self._db.add(row)
        self._db.flush()
        self._audit.record(
            self._db,
            action="social.post_scheduled",
            actor=Actor.user(created_by),
            subject_type="social_account",
            subject_id=account_id,
            after={"draft_id": str(draft_id), "scheduled_at": scheduled_at.isoformat()},
        )
        return row

    def publish_due(self, *, now: datetime, adapter: PublishAdapter | None = None) -> int:
        """Publish due queued posts through the adapter; recheck every gate."""

        publisher = adapter or MockPublishAdapter()
        due = list(
            self._db.execute(
                select(ScheduledPost).where(
                    ScheduledPost.tenant_id == self._tenant_id,
                    ScheduledPost.status == "queued",
                    ScheduledPost.scheduled_at <= now,
                )
            ).scalars()
        )
        published = 0
        for post in due:
            account = self.account(post.account_id)
            if not account.enabled or account.token_expires_at <= now:
                continue
            draft = self._db.get(ContentDraft, post.draft_id)
            if draft is None:
                continue
            try:
                publish_ref = publisher.publish(
                    account_ref=account.account_ref,
                    body=draft.body,
                    idempotency_key=post.idempotency_key,
                )
            except PublishError:
                continue
            post.status = "published"
            post.publish_ref = publish_ref
            published += 1
            self._audit.record(
                self._db,
                action="social.post_published",
                actor=Actor.system(),
                subject_type="social_account",
                subject_id=account.id,
                after={"publish_ref": publish_ref, "adapter": publisher.name},
            )
        self._db.flush()
        return published

    # -- metrics ingestion (task 028b) ------------------------------------

    def ingest_metrics(
        self,
        account_id: UUID,
        *,
        adapter: MetricsAdapter,
        since: datetime,
        now: datetime | None = None,
        scheduled_post_id: UUID | None = None,
    ) -> int:
        """Fetch and store account metrics idempotently. Read-only, no publishing."""

        instant = now or datetime.now(UTC)
        account = self.account(account_id)
        if account.token_expires_at <= instant:
            raise TokenExpiredError("account token has expired")
        stored = 0
        for sample in adapter.fetch(account_ref=account.account_ref, since=since):
            if sample.metric not in _METRICS:
                raise SocialError(f"unknown metric: {sample.metric}")
            if isinstance(sample.value, bool) or sample.value < 0:
                raise SocialError("metric values must be non-negative integers")
            if not sample.idempotency_key.strip():
                raise SocialError("metric sample needs an idempotency key")
            exists = self._db.execute(
                select(SocialMetricSample.id).where(
                    SocialMetricSample.tenant_id == self._tenant_id,
                    SocialMetricSample.account_id == account_id,
                    SocialMetricSample.idempotency_key == sample.idempotency_key,
                )
            ).first()
            if exists is not None:
                continue
            self._db.add(
                SocialMetricSample(
                    tenant_id=self._tenant_id,
                    account_id=account_id,
                    scheduled_post_id=scheduled_post_id,
                    metric=sample.metric,
                    value=sample.value,
                    captured_at=instant,
                    source=adapter.name,
                    idempotency_key=sample.idempotency_key.strip(),
                )
            )
            stored += 1
        self._db.flush()
        self._audit.record(
            self._db,
            action="social.metrics_ingested",
            actor=Actor.system(),
            subject_type="social_account",
            subject_id=account_id,
            after={"stored": stored, "source": adapter.name},
        )
        return stored

    def metrics_summary(self, account_id: UUID) -> dict[str, int]:
        """Latest stored value per metric for an account."""

        rows = self._db.execute(
            select(SocialMetricSample)
            .where(
                SocialMetricSample.tenant_id == self._tenant_id,
                SocialMetricSample.account_id == account_id,
            )
            .order_by(SocialMetricSample.captured_at.desc())
        ).scalars()
        summary: dict[str, int] = {}
        for row in rows:
            summary.setdefault(row.metric, row.value)
        return summary

    # -- inbox triage and gated replies (task 028b) -----------------------

    def record_inbox_item(
        self,
        *,
        account_id: UUID,
        external_ref: str,
        kind: str,
        body: str,
        received_at: datetime,
        created_by: UUID,
    ) -> SocialInboxItem:
        """Store an untrusted comment/DM, triage it deterministically and dedupe by ref."""

        if kind not in _INBOX_KINDS:
            raise SocialError("inbox item kind must be comment or direct_message")
        if not external_ref.strip() or not body.strip():
            raise SocialError("an inbox item needs an external reference and body")
        self.account(account_id)
        existing = (
            self._db.execute(
                select(SocialInboxItem).where(
                    SocialInboxItem.tenant_id == self._tenant_id,
                    SocialInboxItem.account_id == account_id,
                    SocialInboxItem.external_ref == external_ref.strip(),
                )
            )
            .scalars()
            .first()
        )
        if existing is not None:
            return existing
        category = triage(body)
        if category not in _CATEGORIES:  # defensive; triage always returns a known value
            raise SocialError("unknown triage category")
        row = SocialInboxItem(
            tenant_id=self._tenant_id,
            account_id=account_id,
            external_ref=external_ref.strip(),
            kind=kind,
            body=body.strip(),
            received_at=received_at,
            status="triaged",
            category=category,
            created_by=created_by,
        )
        self._db.add(row)
        self._db.flush()
        if category == "complaint":
            self._db.add(
                HumanTask(
                    tenant_id=self._tenant_id,
                    task_type="social.complaint",
                    subject_type="social_inbox_item",
                    subject_id=row.id,
                    title="Social complaint needs a human response",
                    assignee_role="owner",
                    priority="high",
                    status="open",
                )
            )
            self._db.flush()
        self._audit.record(
            self._db,
            action="social.inbox_item_triaged",
            actor=Actor.user(created_by),
            subject_type="social_inbox_item",
            subject_id=row.id,
            after={"kind": kind, "category": category},
        )
        return row

    def draft_reply(
        self,
        *,
        inbox_item_id: UUID,
        body: str,
        requested_by: UUID,
    ) -> SocialReply:
        """Draft an approval-gated reply. Complaints and non-thanks/FAQ are human-led."""

        item = (
            self._db.execute(
                select(SocialInboxItem).where(
                    SocialInboxItem.id == inbox_item_id,
                    SocialInboxItem.tenant_id == self._tenant_id,
                )
            )
            .scalars()
            .first()
        )
        if item is None:
            raise SocialError("inbox_item_not_found")
        if item.category not in _REPLYABLE:
            raise SocialError("only thanks/FAQ items may be replied to; complaints are human-led")
        if not body.strip():
            raise SocialError("a reply body is required")
        already = self._db.execute(
            select(SocialReply.id).where(
                SocialReply.tenant_id == self._tenant_id,
                SocialReply.inbox_item_id == inbox_item_id,
                SocialReply.status.in_(("pending_approval", "approved")),
            )
        ).first()
        if already is not None:
            raise SocialError("reply_already_drafted")
        submission = self._approvals.submit(
            self._db,
            action_type="social.reply",
            subject_type="social_inbox_item",
            subject_id=item.id,
            proposed={
                "inbox_item_id": str(item.id),
                "account_id": str(item.account_id),
                "kind": item.kind,
                "category": item.category,
            },
            requested_by=requested_by,
            value_paise=0,
            tenant_id=self._tenant_id,
        )
        row = SocialReply(
            tenant_id=self._tenant_id,
            inbox_item_id=item.id,
            account_id=item.account_id,
            body=body.strip(),
            status="pending_approval",
            approval_id=submission.approval.id if submission.approval else None,
            created_by=requested_by,
        )
        self._db.add(row)
        self._db.flush()
        self._audit.record(
            self._db,
            action="social.reply_drafted",
            actor=Actor.user(requested_by),
            subject_type="social_inbox_item",
            subject_id=item.id,
            after={
                "reply_id": str(row.id),
                "approval_id": str(row.approval_id) if row.approval_id else None,
                "category": item.category,
            },
        )
        return row


__all__ = ["SocialError", "SocialService", "triage"]
