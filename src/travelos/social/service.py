"""Account controls, scheduling and idempotent mock publishing (task 028a).

A kill switch is per account and defaults OFF. Token expiry blocks scheduling
and publishing; no adapter is called when either gate fails.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from travelos.core.audit import Actor, AuditWriter
from travelos.core.db import DEFAULT_TENANT_ID
from travelos.marketing.models import ContentDraft
from travelos.social.adapter import (
    MockPublishAdapter,
    PublishAdapter,
    PublishError,
    TokenExpiredError,
)
from travelos.social.models import ScheduledPost, SocialAccount

_PLATFORMS = frozenset({"instagram", "facebook", "linkedin", "youtube", "threads", "x"})


class SocialError(Exception):
    """Base class for expected social failures."""


class SocialService:
    def __init__(
        self,
        db: Session,
        *,
        tenant_id: UUID = DEFAULT_TENANT_ID,
        audit: AuditWriter | None = None,
    ) -> None:
        self._db = db
        self._tenant_id = tenant_id
        self._audit = audit or AuditWriter()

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


__all__ = ["SocialError", "SocialService"]
