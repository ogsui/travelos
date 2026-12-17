"""SEO page lifecycle: sources, fact-check, A1 approval, uniqueness and refresh.

Nothing here drafts from model memory and nothing is published automatically.
A page needs cited sources, a recorded human fact check, an approved
`seo.publish` decision and an owner-supplied daily publish cap before it can
become public. Visa/legal pages additionally need staff verification.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from travelos.approval.models import ApprovalRequest
from travelos.approval.service import ApprovalService
from travelos.core.audit import Actor, AuditWriter
from travelos.core.clock import Clock, SystemClock
from travelos.core.db import DEFAULT_TENANT_ID
from travelos.core.models import HumanTask
from travelos.inquiry.models import Inquiry, RequirementRow
from travelos.marketing.models import ContentIdea
from travelos.seo.adapters import QueryRow, SearchConsolePort
from travelos.seo.models import SeoPage, SeoSource
from travelos.seo.quality import check_quality, requires_staff_verification, valid_source_kind

_FACT_CHECK_TASK = "seo.fact_check"
_REFRESH_TASK = "seo.page_refresh"
_CLOSED_INQUIRY_STATES = frozenset(
    {"COMPLETED", "CLOSED", "REJECTED", "EXPIRED", "LOST", "CANCELLED"}
)


class SeoError(RuntimeError):
    """Base class for expected SEO failures."""


class SeoConfigError(SeoError):
    """Owner configuration is missing; fail closed."""


class SeoQualityError(SeoError):
    """A page failed a source/length/uniqueness gate."""


class SeoStateError(SeoError):
    """The page is in the wrong state for the requested transition."""


class SeoThrottled(SeoError):
    """The owner-supplied daily publish cap was reached."""


@dataclass(frozen=True, slots=True)
class SourceIn:
    ref: str
    kind: str


class SeoService:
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

    # -- ideas ------------------------------------------------------------

    def ideas_from_search_console(
        self,
        port: SearchConsolePort | None,
        *,
        created_by: UUID,
        since: datetime,
        limit: int = 50,
    ) -> tuple[ContentIdea, ...]:
        if port is None:
            raise SeoConfigError(
                "NEEDS_CONFIG: Search Console access, official docs and an authorized "
                "property are required; use the mock only with owner approval"
            )
        rows: tuple[QueryRow, ...] = port.top_queries(since, limit)
        created: list[ContentIdea] = []
        for row in rows:
            idea = ContentIdea(
                tenant_id=self._tenant_id,
                source_type="search_console",
                source_ref=f"search-console:{row.query}",
                title=row.query[:200],
                status="new",
                created_by=created_by,
            )
            self._db.add(idea)
            created.append(idea)
        self._db.flush()
        self._audit.record(
            self._db,
            action="seo.ideas_collected",
            actor=Actor.user(created_by),
            subject_type="content_idea",
            after={"source": port.name, "count": len(created)},
        )
        return tuple(created)

    def ideas_from_inquiries(self, *, created_by: UUID, limit: int = 50) -> tuple[ContentIdea, ...]:
        """Deterministic destination-guide ideas from own synthetic inquiries."""

        inquiries = list(
            self._db.execute(
                select(Inquiry)
                .where(
                    Inquiry.tenant_id == self._tenant_id,
                    Inquiry.state.not_in(_CLOSED_INQUIRY_STATES),
                )
                .order_by(Inquiry.created_at.desc())
                .limit(max(1, min(limit, 200)))
            )
            .scalars()
            .all()
        )
        created: list[ContentIdea] = []
        titles: set[str] = set()
        for inquiry in inquiries:
            row = self._db.execute(
                select(RequirementRow)
                .where(
                    RequirementRow.tenant_id == self._tenant_id,
                    RequirementRow.inquiry_id == inquiry.id,
                )
                .order_by(RequirementRow.version.desc())
                .limit(1)
            ).scalar_one_or_none()
            if row is None:
                continue
            destinations = row.data.get("destinations", [])
            if not isinstance(destinations, list):
                continue
            for destination in destinations:
                if not isinstance(destination, str) or not destination.strip():
                    continue
                title = f"Destination guide: {destination.strip()}"[:200]
                if title in titles:
                    continue
                titles.add(title)
                idea = ContentIdea(
                    tenant_id=self._tenant_id,
                    source_type="inquiry",
                    source_ref=str(inquiry.id),
                    title=title,
                    status="new",
                    created_by=created_by,
                )
                self._db.add(idea)
                created.append(idea)
        self._db.flush()
        self._audit.record(
            self._db,
            action="seo.ideas_collected",
            actor=Actor.user(created_by),
            subject_type="content_idea",
            after={"source": "inquiry", "count": len(created)},
        )
        return tuple(created)

    # -- page lifecycle ---------------------------------------------------

    def _page(self, page_id: UUID) -> SeoPage:
        page = self._db.execute(
            select(SeoPage).where(SeoPage.id == page_id, SeoPage.tenant_id == self._tenant_id)
        ).scalar_one_or_none()
        if page is None:
            raise SeoStateError("page_not_found")
        return page

    def _candidates(self, exclude_id: UUID | None) -> dict[str, str]:
        statement = select(SeoPage).where(
            SeoPage.tenant_id == self._tenant_id,
            SeoPage.status != "rejected",
        )
        if exclude_id is not None:
            statement = statement.where(SeoPage.id != exclude_id)
        rows = self._db.execute(statement).scalars().all()
        return {str(page.id): page.body for page in rows}

    def _quality(
        self,
        *,
        body: str,
        sources: Sequence[str],
        threshold: float,
        min_words: int,
        exclude_id: UUID | None,
    ) -> None:
        result = check_quality(
            body=body,
            sources=sources,
            threshold=threshold,
            min_words=min_words,
            candidates=self._candidates(exclude_id),
        )
        if not result.passed:
            raise SeoQualityError(", ".join(result.reasons))

    def create_page(
        self,
        *,
        idea_id: UUID,
        slug: str,
        kind: str,
        title: str,
        body: str,
        sources: Sequence[SourceIn],
        created_by: UUID,
        similarity_threshold: float,
        min_words: int,
    ) -> SeoPage:
        try:
            requires_staff_verification(kind)
        except ValueError as exc:
            raise SeoConfigError(str(exc)) from exc
        if any(not valid_source_kind(source.kind) for source in sources):
            raise SeoConfigError("unknown source kind")
        if not slug.strip() or not title.strip() or not body.strip():
            raise SeoError("a page needs a slug, title and body")
        self._quality(
            body=body,
            sources=[source.ref for source in sources],
            threshold=similarity_threshold,
            min_words=min_words,
            exclude_id=None,
        )
        page = SeoPage(
            tenant_id=self._tenant_id,
            idea_id=idea_id,
            slug=slug.strip()[:200],
            kind=kind,
            title=title.strip()[:200],
            body=body.strip(),
            status="draft",
            source_count=len(sources),
            quality_threshold_bps=round(similarity_threshold * 10_000),
            min_words=min_words,
            created_by=created_by,
        )
        self._db.add(page)
        self._db.flush()
        for source in sources:
            self._db.add(
                SeoSource(
                    tenant_id=self._tenant_id,
                    page_id=page.id,
                    ref=source.ref.strip()[:500],
                    kind=source.kind,
                )
            )
        self._db.flush()
        self._audit.record(
            self._db,
            action="seo.page_created",
            actor=Actor.user(created_by),
            subject_type="seo_page",
            subject_id=page.id,
            after={"kind": kind, "slug": page.slug, "source_count": len(sources)},
        )
        return page

    def request_fact_check(self, page_id: UUID, requested_by: UUID) -> HumanTask:
        page = self._page(page_id)
        if page.status != "draft" or page.source_count < 1:
            raise SeoStateError("page_not_ready_for_fact_check")
        existing = self._db.execute(
            select(HumanTask).where(
                HumanTask.tenant_id == self._tenant_id,
                HumanTask.task_type == _FACT_CHECK_TASK,
                HumanTask.subject_type == "seo_page",
                HumanTask.subject_id == page.id,
                HumanTask.status.in_(("open", "in_progress")),
            )
        ).scalar_one_or_none()
        if existing is not None:
            return existing
        task = HumanTask(
            tenant_id=self._tenant_id,
            task_type=_FACT_CHECK_TASK,
            subject_type="seo_page",
            subject_id=page.id,
            title=f"Fact-check SEO page: {page.title[:120]}",
            assignee_role="agent",
            priority="normal",
        )
        self._db.add(task)
        page.status = "pending_fact_check"
        self._db.flush()
        self._audit.record(
            self._db,
            action="seo.fact_check_requested",
            actor=Actor.user(requested_by),
            subject_type="seo_page",
            subject_id=page.id,
        )
        return task

    def record_fact_check(
        self,
        page_id: UUID,
        reviewer_id: UUID,
        *,
        passed: bool,
        staff_verified: bool = False,
    ) -> SeoPage:
        page = self._page(page_id)
        if page.status not in {"pending_fact_check", "fact_checked"}:
            raise SeoStateError("no_pending_fact_check")
        if not passed:
            page.status = "rejected"
            self._db.flush()
            self._audit.record(
                self._db,
                action="seo.fact_check_recorded",
                actor=Actor.user(reviewer_id),
                subject_type="seo_page",
                subject_id=page.id,
                after={"passed": False},
            )
            return page
        if requires_staff_verification(page.kind) and not staff_verified:
            raise SeoStateError("staff verification required for visa and legal pages")
        now = self._clock.now()
        page.fact_check_by = reviewer_id
        page.fact_check_at = now
        page.status = "fact_checked"
        if staff_verified:
            page.staff_verified_by = reviewer_id
            page.staff_verified_at = now
        for source in self._db.execute(
            select(SeoSource).where(
                SeoSource.tenant_id == self._tenant_id, SeoSource.page_id == page.id
            )
        ).scalars():
            source.verified_by = reviewer_id
            source.verified_at = now
        self._db.flush()
        self._audit.record(
            self._db,
            action="seo.fact_check_recorded",
            actor=Actor.user(reviewer_id),
            subject_type="seo_page",
            subject_id=page.id,
            after={"passed": True, "staff_verified": staff_verified},
        )
        return page

    def submit_publish(self, page_id: UUID, requested_by: UUID) -> SeoPage:
        page = self._page(page_id)
        if page.status != "fact_checked" or page.fact_check_at is None:
            raise SeoStateError("page_not_fact_checked")
        self._quality(
            body=page.body,
            sources=[source.ref for source in self._sources(page.id)],
            threshold=page.quality_threshold_bps / 10_000,
            min_words=page.min_words,
            exclude_id=page.id,
        )
        submission = self._approvals.submit(
            self._db,
            action_type="seo.publish",
            subject_type="seo_page",
            subject_id=page.id,
            proposed={
                "page_id": str(page.id),
                "slug": page.slug,
                "kind": page.kind,
                "source_refs": [source.ref for source in self._sources(page.id)],
            },
            requested_by=requested_by,
            value_paise=0,
            tenant_id=self._tenant_id,
        )
        page.status = "pending_approval"
        page.approval_id = submission.approval.id if submission.approval is not None else None
        self._db.flush()
        self._audit.record(
            self._db,
            action="seo.publish_requested",
            actor=Actor.user(requested_by),
            subject_type="seo_page",
            subject_id=page.id,
            after={"approval_id": str(page.approval_id) if page.approval_id else None},
        )
        return page

    def publish(
        self,
        page_id: UUID,
        *,
        approver_id: UUID,
        max_per_day: int,
        review_interval_days: int,
    ) -> SeoPage:
        if max_per_day < 1:
            raise ValueError("max_per_day must be positive")
        if review_interval_days < 1:
            raise ValueError("review_interval_days must be positive")
        page = self._page(page_id)
        if page.status != "pending_approval" or page.approval_id is None:
            raise SeoStateError("fact_check_and_approval_required")
        approval = self._db.get(ApprovalRequest, page.approval_id)
        if approval is None or approval.status != "approved" or approval.final != approval.proposed:
            raise SeoStateError("publish_approval_not_approved")
        if page.source_count < 1 or page.fact_check_at is None:
            raise SeoStateError("sources_and_fact_check_required")
        if requires_staff_verification(page.kind) and page.staff_verified_at is None:
            raise SeoStateError("staff verification required for visa and legal pages")
        self._quality(
            body=page.body,
            sources=[source.ref for source in self._sources(page.id)],
            threshold=page.quality_threshold_bps / 10_000,
            min_words=page.min_words,
            exclude_id=page.id,
        )
        now = self._clock.now()
        day_start = now.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
        published_today = int(
            self._db.execute(
                select(func.count(SeoPage.id)).where(
                    SeoPage.tenant_id == self._tenant_id,
                    SeoPage.status == "published",
                    SeoPage.published_at >= day_start,
                )
            ).scalar_one()
        )
        if published_today >= max_per_day:
            raise SeoThrottled("publish_throttle")
        page.status = "published"
        page.published_at = now
        page.last_reviewed_at = now
        page.review_interval_days = review_interval_days
        page.next_review_at = now + timedelta(days=review_interval_days)
        self._db.flush()
        self._audit.record(
            self._db,
            action="seo.page_published",
            actor=Actor.user(approver_id),
            subject_type="seo_page",
            subject_id=page.id,
            after={"slug": page.slug, "kind": page.kind, "source_count": page.source_count},
        )
        self._db.flush()
        return page

    # -- read and refresh -------------------------------------------------

    def _sources(self, page_id: UUID) -> tuple[SeoSource, ...]:
        return tuple(
            self._db.execute(
                select(SeoSource).where(
                    SeoSource.tenant_id == self._tenant_id, SeoSource.page_id == page_id
                )
            ).scalars()
        )

    def published_pages(self) -> list[dict[str, object]]:
        pages = self._db.execute(
            select(SeoPage).where(
                SeoPage.tenant_id == self._tenant_id, SeoPage.status == "published"
            )
        ).scalars()
        result: list[dict[str, object]] = []
        for page in pages:
            updated = page.last_reviewed_at or page.published_at
            updated_at = updated.isoformat() if updated is not None else ""
            result.append(
                {
                    "slug": page.slug,
                    "kind": page.kind,
                    "title": page.title,
                    "body": page.body,
                    "sources": [source.ref for source in self._sources(page.id)],
                    "updated_at": updated_at,
                }
            )
        return sorted(result, key=lambda item: str(item["slug"]))

    def create_refresh_tasks(self, *, now: datetime) -> int:
        due = list(
            self._db.execute(
                select(SeoPage).where(
                    SeoPage.tenant_id == self._tenant_id,
                    SeoPage.status == "published",
                    SeoPage.next_review_at <= now,
                )
            ).scalars()
        )
        created = 0
        for page in due:
            existing = self._db.execute(
                select(HumanTask.id).where(
                    HumanTask.tenant_id == self._tenant_id,
                    HumanTask.task_type == _REFRESH_TASK,
                    HumanTask.subject_type == "seo_page",
                    HumanTask.subject_id == page.id,
                    HumanTask.status.in_(("open", "in_progress")),
                )
            ).scalar_one_or_none()
            if existing is not None:
                continue
            self._db.add(
                HumanTask(
                    tenant_id=self._tenant_id,
                    task_type=_REFRESH_TASK,
                    subject_type="seo_page",
                    subject_id=page.id,
                    title=f"Refresh SEO page: {page.title[:120]}",
                    assignee_role="agent",
                    priority="normal",
                )
            )
            page.next_review_at = now + timedelta(days=page.review_interval_days)
            created += 1
            self._audit.record(
                self._db,
                action="seo.refresh_task_created",
                actor=Actor.system(),
                subject_type="seo_page",
                subject_id=page.id,
            )
        self._db.flush()
        return created


__all__ = [
    "SeoConfigError",
    "SeoError",
    "SeoQualityError",
    "SeoService",
    "SeoStateError",
    "SeoThrottled",
    "SourceIn",
]
