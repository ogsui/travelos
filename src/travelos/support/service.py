"""Grounded support answers and human-only change/cancel/refund requests.

No LLM call and no customer send lives here. An answer is grounded only when it
comes from an approved KB article with a source reference; otherwise the reply
falls back to "let me confirm with our team".
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from travelos.booking.models import Booking
from travelos.core.audit import Actor, AuditWriter
from travelos.core.db import DEFAULT_TENANT_ID
from travelos.core.models import HumanTask
from travelos.support.models import KbArticle, SupportRequest

FALLBACK = "Let me confirm with our team."
_INTENTS = frozenset(
    {"status", "baggage", "check_in", "documents", "change", "cancel", "refund", "visa"}
)
_KINDS = frozenset({"change", "cancel", "refund"})


class SupportError(Exception):
    """Base class for expected support failures."""


class SupportConfigError(SupportError):
    """Approved KB or charge rules are missing; fail closed."""


@dataclass(frozen=True, slots=True)
class SupportAnswer:
    text: str
    grounded: bool
    source_ref: str | None
    article_id: UUID | None

    def to_dict(self) -> dict[str, object]:
        return {
            "text": self.text,
            "grounded": self.grounded,
            "source_ref": self.source_ref,
            "article_id": str(self.article_id) if self.article_id else None,
        }


def normalize_question(value: str) -> str:
    return re.sub(r"\s+", " ", value.strip().lower())


def ground_answer(intent: str, question: str, articles: Sequence[KbArticle]) -> SupportAnswer:
    """Pure grounding check over approved articles; no DB and no LLM."""

    if intent not in _INTENTS:
        return SupportAnswer(FALLBACK, False, None, None)
    key = normalize_question(question)
    for article in sorted(articles, key=lambda item: item.version, reverse=True):
        if article.active and article.intent == intent and article.question_key == key:
            return SupportAnswer(article.body, True, article.source_ref, article.id)
    return SupportAnswer(FALLBACK, False, None, None)


def compute_charge(*, kind: str, charge_rules: dict[str, int]) -> int:
    """Exact integer paise from stored rules; no default charge is invented."""

    if kind not in _KINDS:
        raise SupportError("unknown support request kind")
    value = charge_rules.get(kind)
    if value is None or isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise SupportConfigError("NEEDS_CONFIG: no approved charge for this request kind")
    return value


class SupportService:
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

    def add_article(
        self,
        *,
        intent: str,
        question_key: str,
        body: str,
        source_ref: str,
        approved_by: UUID,
        version: int = 1,
        now: datetime | None = None,
    ) -> KbArticle:
        """Store an approved article. The content must come from a human/source."""

        if intent not in _INTENTS:
            raise SupportError("unknown support intent")
        if not body.strip() or not source_ref.strip():
            raise SupportError("an article needs body text and a source reference")
        if version < 1:
            raise SupportError("article version must be at least 1")
        article = KbArticle(
            tenant_id=self._tenant_id,
            intent=intent,
            question_key=normalize_question(question_key),
            body=body.strip(),
            source_ref=source_ref.strip(),
            approved_by=approved_by,
            approved_at=now or datetime.now(UTC),
            version=version,
            active=True,
        )
        self._db.add(article)
        self._db.flush()
        self._audit.record(
            self._db,
            action="support.kb_article_added",
            actor=Actor.user(approved_by),
            subject_type="kb_article",
            subject_id=article.id,
            after={"intent": intent, "version": version, "source": source_ref.strip()},
        )
        return article

    def answer(self, *, intent: str, question: str) -> SupportAnswer:
        """Grounded only on an active approved article; otherwise fall back."""

        key = normalize_question(question)
        rows = list(
            self._db.execute(
                select(KbArticle)
                .where(
                    KbArticle.tenant_id == self._tenant_id,
                    KbArticle.intent == intent,
                    KbArticle.question_key == key,
                    KbArticle.active.is_(True),
                )
                .order_by(KbArticle.version.desc())
            ).scalars()
        )
        return ground_answer(intent, question, rows)

    def create_request(
        self,
        *,
        booking_id: UUID,
        kind: str,
        reason_code: str,
        requested_by: UUID,
        charge_paise: int | None = None,
        currency: str | None = None,
    ) -> SupportRequest:
        """Record a human task only: nothing is changed, cancelled or refunded."""

        if kind not in _KINDS:
            raise SupportError("unknown support request kind")
        if not reason_code.strip():
            raise SupportError("a reason code is required")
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
            raise SupportError("booking_not_found")
        if charge_paise is not None:
            if isinstance(charge_paise, bool) or charge_paise < 0:
                raise SupportError("charge must be non-negative integer paise")
            if currency != booking.currency:
                raise SupportConfigError("charge currency must match the booking")
        row = SupportRequest(
            tenant_id=self._tenant_id,
            booking_id=booking_id,
            kind=kind,
            status="requested",
            charge_paise=charge_paise,
            currency=currency if charge_paise is not None else None,
            reason_code=reason_code.strip(),
            requested_by=requested_by,
        )
        self._db.add(row)
        self._db.flush()
        self._db.add(
            HumanTask(
                tenant_id=self._tenant_id,
                task_type="support.request_execution",
                subject_type="support_request",
                subject_id=row.id,
                title=f"Support request needs human execution: {kind}",
                assignee_role="agent",
                priority="high" if kind in ("cancel", "refund") else "normal",
                status="open",
            )
        )
        self._db.flush()
        self._audit.record(
            self._db,
            action="support.request_recorded",
            actor=Actor.user(requested_by),
            subject_type="support_request",
            subject_id=row.id,
            after={
                "kind": kind,
                "reason": reason_code.strip(),
                "charge_paise": charge_paise,
            },
        )
        return row


__all__ = [
    "FALLBACK",
    "SupportAnswer",
    "SupportConfigError",
    "SupportError",
    "SupportService",
    "compute_charge",
    "ground_answer",
    "normalize_question",
]
