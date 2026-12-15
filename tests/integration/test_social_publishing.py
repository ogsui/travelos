"""Integration tests for mock publishing, token expiry and kill switches (028a).

All accounts and posts are synthetic; no platform API is contacted.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from quote_fixtures import make_user
from sqlalchemy.orm import Session

from travelos.core.db import DEFAULT_TENANT_ID
from travelos.marketing.models import ContentDraft, ContentIdea
from travelos.social.adapter import MockPublishAdapter, TokenExpiredError
from travelos.social.service import SocialError, SocialService

NOW = datetime(2026, 12, 20, 9, 0, tzinfo=UTC)


def seed_approved_draft(db: Session) -> ContentDraft:
    creator = make_user(db)
    idea = ContentIdea(
        tenant_id=DEFAULT_TENANT_ID,
        source_type="offer",
        source_ref="synthetic-offer",
        title="Synthetic social idea",
        status="new",
        created_by=creator.id,
    )
    db.add(idea)
    db.flush()
    draft = ContentDraft(
        tenant_id=DEFAULT_TENANT_ID,
        idea_id=idea.id,
        channel="instagram",
        body="Synthetic approved caption",
        status="approved",
        created_by=creator.id,
    )
    db.add(draft)
    db.flush()
    return draft


def test_mock_publish_end_to_end_with_kill_switch_and_idempotency(db: Session) -> None:
    creator = make_user(db)
    draft = seed_approved_draft(db)
    target = SocialService(db)
    account = target.register_account(
        platform="instagram",
        account_ref="synthetic-page-1",
        token_ref="secret-store://synthetic-token",
        token_expires_at=NOW + timedelta(days=30),
        created_by=creator.id,
    )
    assert account.enabled is False
    assert account.token_ref.startswith("secret-store://")

    with pytest.raises(SocialError, match="account_kill_switch_off"):
        target.schedule_post(
            draft_id=draft.id,
            account_id=account.id,
            scheduled_at=NOW,
            idempotency_key="schedule-1",
            created_by=creator.id,
            now=NOW,
        )

    target.set_account_enabled(account.id, enabled=True, actor_id=creator.id)
    post = target.schedule_post(
        draft_id=draft.id,
        account_id=account.id,
        scheduled_at=NOW + timedelta(hours=2),
        idempotency_key="schedule-1",
        created_by=creator.id,
        now=NOW,
    )
    adapter = MockPublishAdapter()
    assert target.publish_due(now=NOW, adapter=adapter) == 0
    assert target.publish_due(now=NOW + timedelta(hours=3), adapter=adapter) == 1
    assert post.status == "published"
    assert post.publish_ref and post.publish_ref.startswith("mock-publish-")
    assert target.publish_due(now=NOW + timedelta(hours=4), adapter=adapter) == 0


def test_publish_due_rechecks_kill_switch(db: Session) -> None:
    """Disabling an account after scheduling stops a due post at publish time."""

    creator = make_user(db)
    draft = seed_approved_draft(db)
    target = SocialService(db)
    account = target.register_account(
        platform="threads",
        account_ref="synthetic-page-4",
        token_ref="secret-store://synthetic-token",
        token_expires_at=NOW + timedelta(days=30),
        created_by=creator.id,
    )
    target.set_account_enabled(account.id, enabled=True, actor_id=creator.id)
    post = target.schedule_post(
        draft_id=draft.id,
        account_id=account.id,
        scheduled_at=NOW,
        idempotency_key="schedule-5",
        created_by=creator.id,
        now=NOW,
    )
    target.set_account_enabled(account.id, enabled=False, actor_id=creator.id)
    adapter = MockPublishAdapter()
    assert target.publish_due(now=NOW + timedelta(hours=1), adapter=adapter) == 0
    assert adapter.calls == 0
    assert post.status == "queued"


def test_token_expiry_blocks_scheduling_and_publishing(db: Session) -> None:
    creator = make_user(db)
    draft = seed_approved_draft(db)
    target = SocialService(db)
    expired = target.register_account(
        platform="linkedin",
        account_ref="synthetic-page-2",
        token_ref="secret-store://expired",
        token_expires_at=NOW - timedelta(minutes=1),
        created_by=creator.id,
    )
    target.set_account_enabled(expired.id, enabled=True, actor_id=creator.id)
    with pytest.raises(TokenExpiredError):
        target.schedule_post(
            draft_id=draft.id,
            account_id=expired.id,
            scheduled_at=NOW,
            idempotency_key="schedule-3",
            created_by=creator.id,
            now=NOW,
        )

    expiring = target.register_account(
        platform="facebook",
        account_ref="synthetic-page-3",
        token_ref="secret-store://expiring",
        token_expires_at=NOW + timedelta(hours=1),
        created_by=creator.id,
    )
    target.set_account_enabled(expiring.id, enabled=True, actor_id=creator.id)
    target.schedule_post(
        draft_id=draft.id,
        account_id=expiring.id,
        scheduled_at=NOW + timedelta(hours=2),
        idempotency_key="schedule-4",
        created_by=creator.id,
        now=NOW,
    )
    adapter = MockPublishAdapter()
    assert target.publish_due(now=NOW + timedelta(hours=3), adapter=adapter) == 0
    assert adapter.calls == 0
