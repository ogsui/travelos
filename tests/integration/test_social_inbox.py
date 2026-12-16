"""Integration tests for metrics ingestion and gated replies (task 028b).

All accounts, comments and metrics are synthetic; no platform API is contacted
and nothing is sent.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from quote_fixtures import make_user
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from travelos.core.models import HumanTask
from travelos.social.adapter import MetricSample, MockMetricsAdapter, TokenExpiredError
from travelos.social.models import SocialAccount
from travelos.social.service import SocialError, SocialService

NOW = datetime(2026, 12, 20, 9, 0, tzinfo=UTC)


def seed_account(
    db: Session, *, platform: str = "instagram", expires_at: datetime | None = None
) -> tuple[SocialService, SocialAccount, UUID]:
    creator = make_user(db)
    target = SocialService(db)
    account = target.register_account(
        platform=platform,
        account_ref=f"synthetic-{platform}-{uuid4().hex[:6]}",
        token_ref="secret-store://synthetic-token",
        token_expires_at=expires_at or (NOW + timedelta(days=30)),
        created_by=creator.id,
    )
    target.set_account_enabled(account.id, enabled=True, actor_id=creator.id)
    return target, account, creator.id


def test_metrics_ingestion_is_idempotent_and_token_gated(db: Session) -> None:
    target, account, _creator = seed_account(db)
    samples = [MetricSample("impressions", 100, "m-1"), MetricSample("likes", 5, "m-2")]
    assert (
        target.ingest_metrics(
            account.id,
            adapter=MockMetricsAdapter(samples),
            since=NOW - timedelta(days=1),
            now=NOW,
        )
        == 2
    )
    assert (
        target.ingest_metrics(
            account.id,
            adapter=MockMetricsAdapter(samples),
            since=NOW - timedelta(days=1),
            now=NOW,
        )
        == 0
    )
    assert target.metrics_summary(account.id) == {"impressions": 100, "likes": 5}

    expired_target, expired_account, _ = seed_account(
        db, platform="linkedin", expires_at=NOW - timedelta(minutes=1)
    )
    with pytest.raises(TokenExpiredError):
        expired_target.ingest_metrics(
            expired_account.id,
            adapter=MockMetricsAdapter(samples),
            since=NOW,
            now=NOW,
        )


def test_metrics_reject_negative_or_unknown_values(db: Session) -> None:
    target, account, _creator = seed_account(db)
    with pytest.raises(SocialError):
        target.ingest_metrics(
            account.id,
            adapter=MockMetricsAdapter([MetricSample("likes", -1, "neg")]),
            since=NOW,
            now=NOW,
        )
    with pytest.raises(SocialError):
        target.ingest_metrics(
            account.id,
            adapter=MockMetricsAdapter([MetricSample("bogus", 1, "bad")]),
            since=NOW,
            now=NOW,
        )


def test_inbox_items_are_triaged_deduped_and_complaints_escalate(db: Session) -> None:
    target, account, creator = seed_account(db)
    thanks = target.record_inbox_item(
        account_id=account.id,
        external_ref="c-1",
        kind="comment",
        body="Thanks so much!",
        received_at=NOW,
        created_by=creator,
    )
    assert thanks.category == "thanks"
    assert thanks.status == "triaged"

    again = target.record_inbox_item(
        account_id=account.id,
        external_ref="c-1",
        kind="comment",
        body="A different body must not overwrite",
        received_at=NOW,
        created_by=creator,
    )
    assert again.id == thanks.id
    assert again.body == "Thanks so much!"

    complaint = target.record_inbox_item(
        account_id=account.id,
        external_ref="dm-1",
        kind="direct_message",
        body="I want a refund, worst trip",
        received_at=NOW,
        created_by=creator,
    )
    assert complaint.category == "complaint"
    tasks = (
        db.execute(select(HumanTask).where(HumanTask.subject_id == complaint.id)).scalars().all()
    )
    assert len(tasks) == 1
    assert tasks[0].task_type == "social.complaint"


def test_inbox_body_is_encrypted_at_rest(db: Session) -> None:
    target, account, creator = seed_account(db)
    item = target.record_inbox_item(
        account_id=account.id,
        external_ref="c-enc",
        kind="comment",
        body="synthetic private message text",
        received_at=NOW,
        created_by=creator,
    )
    raw = db.execute(
        text("SELECT body FROM social_inbox_items WHERE id = :id"), {"id": item.id}
    ).scalar_one()
    assert isinstance(raw, str)
    assert "synthetic private" not in raw
    assert raw.startswith("enc:v1:")
    assert item.body == "synthetic private message text"


def test_replies_are_approval_gated_and_complaints_blocked(db: Session) -> None:
    target, account, creator = seed_account(db)
    thanks = target.record_inbox_item(
        account_id=account.id,
        external_ref="c-2",
        kind="comment",
        body="Thank you!",
        received_at=NOW,
        created_by=creator,
    )
    reply = target.draft_reply(
        inbox_item_id=thanks.id,
        body="So glad you enjoyed it!",
        requested_by=creator,
    )
    assert reply.status == "pending_approval"
    assert reply.approval_id is not None
    with pytest.raises(SocialError, match="reply_already_drafted"):
        target.draft_reply(
            inbox_item_id=thanks.id,
            body="A second reply",
            requested_by=creator,
        )

    complaint = target.record_inbox_item(
        account_id=account.id,
        external_ref="dm-2",
        kind="direct_message",
        body="This is a complaint about a refund",
        received_at=NOW,
        created_by=creator,
    )
    with pytest.raises(SocialError):
        target.draft_reply(
            inbox_item_id=complaint.id,
            body="Sorry about that",
            requested_by=creator,
        )

    faq = target.record_inbox_item(
        account_id=account.id,
        external_ref="c-3",
        kind="comment",
        body="What is the price?",
        received_at=NOW,
        created_by=creator,
    )
    with pytest.raises(SocialError):
        target.draft_reply(
            inbox_item_id=faq.id,
            body="   ",
            requested_by=creator,
        )
