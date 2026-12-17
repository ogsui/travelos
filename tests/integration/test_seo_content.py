"""SEO pages: sources, fact-check, approval, uniqueness and refresh gates."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from sqlalchemy import select, text

from travelos.approval.models import ApprovalRequest
from travelos.core.db import DEFAULT_TENANT_ID
from travelos.core.models import HumanTask
from travelos.marketing.models import ContentIdea
from travelos.seo.adapters import MockSearchConsole, QueryRow
from travelos.seo.models import SeoPage
from travelos.seo.service import (
    SeoConfigError,
    SeoQualityError,
    SeoService,
    SeoStateError,
    SeoThrottled,
    SourceIn,
)

pytestmark = pytest.mark.integration

BODY = "synthetic guide about family holidays on the sample coast " * 5
BODY_TWO = "distinct guide about corporate travel in the sample highlands " * 5
SOURCES = ("https://example.test/guide-source",)
THRESHOLD = 0.8
MIN_WORDS = 20


def new_idea(db, user_id: UUID, title: str = "Synthetic guide idea") -> ContentIdea:
    idea = ContentIdea(
        tenant_id=DEFAULT_TENANT_ID,
        source_type="offer",
        source_ref="synthetic-offer",
        title=title,
        status="new",
        created_by=user_id,
    )
    db.add(idea)
    db.flush()
    return idea


def new_page(
    service: SeoService,
    db,
    user_id: UUID,
    slug: str,
    *,
    kind: str = "destination_guide",
    body: str = BODY,
    sources: tuple[str, ...] = SOURCES,
) -> SeoPage:
    idea = new_idea(db, user_id, f"Idea for {slug}")
    return service.create_page(
        idea_id=idea.id,
        slug=slug,
        kind=kind,
        title=f"Synthetic {slug}",
        body=body,
        sources=[SourceIn(ref=ref, kind="official") for ref in sources],
        created_by=user_id,
        similarity_threshold=THRESHOLD,
        min_words=MIN_WORDS,
    )


def approve(db, page: SeoPage, user_id: UUID) -> None:
    approval = db.get(ApprovalRequest, page.approval_id)
    assert approval is not None
    approval.status = "approved"
    approval.final = dict(approval.proposed)
    approval.reviewer_id = user_id
    approval.approvals_count = approval.approvals_needed
    approval.decided_at = datetime.now(UTC)
    db.flush()


def test_page_without_sources_cannot_be_created_or_published(db_factory, make_user) -> None:
    user = make_user()
    with db_factory() as db:
        service = SeoService(db)
        idea = new_idea(db, user.id)
        with pytest.raises(SeoQualityError, match="no_sources"):
            service.create_page(
                idea_id=idea.id,
                slug="no-source",
                kind="destination_guide",
                title="No source",
                body=BODY,
                sources=[],
                created_by=user.id,
                similarity_threshold=THRESHOLD,
                min_words=MIN_WORDS,
            )
        assert db.execute(select(SeoPage.id)).scalars().all() == []


def test_full_lifecycle_needs_fact_check_and_approval(db_factory, make_user) -> None:
    user = make_user()
    with db_factory() as db:
        service = SeoService(db)
        page = new_page(service, db, user.id, "kerala-family-guide")
        with pytest.raises(SeoStateError, match="fact_check"):
            service.publish(
                page.id,
                approver_id=user.id,
                max_per_day=5,
                review_interval_days=90,
            )

        service.request_fact_check(page.id, user.id)
        tasks = (
            db.execute(select(HumanTask).where(HumanTask.task_type == "seo.fact_check"))
            .scalars()
            .all()
        )
        assert len(tasks) == 1

        service.record_fact_check(page.id, user.id, passed=True)
        service.submit_publish(page.id, user.id)
        approve(db, page, user.id)
        published = service.publish(
            page.id,
            approver_id=user.id,
            max_per_day=5,
            review_interval_days=90,
        )
        assert published.status == "published"
        assert published.fact_check_at is not None
        assert published.next_review_at is not None

        audit = (
            db.execute(text("SELECT action FROM audit_log WHERE action LIKE 'seo.%'"))
            .scalars()
            .all()
        )
        assert "seo.page_published" in audit
        assert "seo.fact_check_recorded" in audit


def test_near_duplicate_page_is_rejected(db_factory, make_user) -> None:
    user = make_user()
    with db_factory() as db:
        service = SeoService(db)
        first = new_page(service, db, user.id, "first-guide")
        first.status = "published"
        first.fact_check_at = datetime.now(UTC)
        db.flush()
        with pytest.raises(SeoQualityError, match="near_duplicate"):
            new_page(service, db, user.id, "copy-guide", body=BODY.upper())


def test_visa_page_requires_staff_verification(db_factory, make_user) -> None:
    user = make_user()
    with db_factory() as db:
        service = SeoService(db)
        page = new_page(service, db, user.id, "visa-rules", kind="visa")
        service.request_fact_check(page.id, user.id)
        with pytest.raises(SeoStateError, match="staff"):
            service.record_fact_check(page.id, user.id, passed=True)
        service.record_fact_check(page.id, user.id, passed=True, staff_verified=True)
        assert page.fact_check_at is not None
        assert page.staff_verified_at is not None


def test_publish_throttle_is_owner_supplied_and_enforced(db_factory, make_user) -> None:
    user = make_user()
    with db_factory() as db:
        service = SeoService(db)
        first = new_page(service, db, user.id, "guide-one")
        service.request_fact_check(first.id, user.id)
        service.record_fact_check(first.id, user.id, passed=True)
        service.submit_publish(first.id, user.id)
        approve(db, first, user.id)
        service.publish(first.id, approver_id=user.id, max_per_day=1, review_interval_days=90)

        second = new_page(service, db, user.id, "guide-two", body=BODY_TWO)
        service.request_fact_check(second.id, user.id)
        service.record_fact_check(second.id, user.id, passed=True)
        service.submit_publish(second.id, user.id)
        approve(db, second, user.id)
        with pytest.raises(SeoThrottled, match="publish_throttle"):
            service.publish(second.id, approver_id=user.id, max_per_day=1, review_interval_days=90)
        with pytest.raises(ValueError, match="max_per_day"):
            service.publish(second.id, approver_id=user.id, max_per_day=0, review_interval_days=90)


def test_refresh_tasks_are_idempotent(db_factory, make_user) -> None:
    user = make_user()
    now = datetime.now(UTC)
    with db_factory() as db:
        service = SeoService(db)
        page = new_page(service, db, user.id, "refresh-me")
        page.status = "published"
        page.fact_check_at = now - timedelta(days=100)
        page.next_review_at = now - timedelta(days=1)
        db.flush()
        assert service.create_refresh_tasks(now=now) == 1
        assert service.create_refresh_tasks(now=now) == 0
        assert db.execute(select(HumanTask.id)).scalars().all() != []


def test_ideas_come_from_mock_search_console_and_own_inquiries(db_factory, make_user) -> None:
    user = make_user()
    with db_factory() as db:
        service = SeoService(db)
        ideas = service.ideas_from_search_console(
            MockSearchConsole((QueryRow("kerala family holiday", 80, 3),)),
            created_by=user.id,
            since=datetime.now(UTC) - timedelta(days=7),
            limit=10,
        )
        assert len(ideas) == 1
        assert ideas[0].source_type == "search_console"
        assert ideas[0].title == "kerala family holiday"

        with pytest.raises(SeoConfigError, match="NEEDS_CONFIG"):
            service.ideas_from_search_console(
                None,
                created_by=user.id,
                since=datetime.now(UTC) - timedelta(days=7),
                limit=10,
            )


def test_public_endpoint_returns_only_published_pages(auth_client, db_factory, make_user) -> None:
    user = make_user()
    with db_factory() as db:
        service = SeoService(db)
        page = new_page(service, db, user.id, "public-guide")
        service.request_fact_check(page.id, user.id)
        service.record_fact_check(page.id, user.id, passed=True)
        service.submit_publish(page.id, user.id)
        approve(db, page, user.id)
        service.publish(page.id, approver_id=user.id, max_per_day=5, review_interval_days=90)
        new_page(service, db, user.id, "still-draft", body=BODY_TWO)
        db.commit()

    response = auth_client.get("/seo/pages")
    assert response.status_code == 200
    slugs = [item["slug"] for item in response.json()]
    assert slugs == ["public-guide"]
