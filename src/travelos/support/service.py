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

from travelos.approval.service import ApprovalService
from travelos.booking.models import Booking
from travelos.core.audit import Actor, AuditWriter
from travelos.core.db import DEFAULT_TENANT_ID
from travelos.core.models import HumanTask
from travelos.inquiry.models import MessageDraft
from travelos.support.models import KbArticle, SupportIncident, SupportRequest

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


_COMPLAINT_KEYWORDS: dict[str, str] = {
    "refund": "refund_mention",
    "complaint": "complaint_word",
    "angry": "anger",
    "not happy": "dissatisfaction",
    "worst": "dissatisfaction",
    "compensation": "compensation",
}


def detect_complaint(text: str) -> tuple[str, ...]:
    """Deterministic keyword scan; a human still leads every complaint."""

    lowered = text.lower()
    return tuple(sorted({code for word, code in _COMPLAINT_KEYWORDS.items() if word in lowered}))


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
        approvals: ApprovalService | None = None,
    ) -> None:
        self._db = db
        self._tenant_id = tenant_id
        self._audit = audit or AuditWriter()
        self._approvals = approvals or ApprovalService()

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

    def _incident(
        self,
        *,
        booking_id: UUID | None,
        kind: str,
        signal_code: str,
        source_ref: str,
        severity: str,
        detected_by: UUID,
        task_title: str,
        assignee_role: str,
        priority: str,
    ) -> SupportIncident:
        incident = SupportIncident(
            tenant_id=self._tenant_id,
            booking_id=booking_id,
            kind=kind,
            signal_code=signal_code,
            source_ref=source_ref,
            severity=severity,
            status="open",
            detected_by=detected_by,
        )
        self._db.add(incident)
        self._db.flush()
        self._db.add(
            HumanTask(
                tenant_id=self._tenant_id,
                task_type="support.incident",
                subject_type="support_incident",
                subject_id=incident.id,
                title=task_title[:200],
                assignee_role=assignee_role,
                priority=priority,
                status="open",
            )
        )
        self._db.flush()
        self._audit.record(
            self._db,
            action="support.incident_recorded",
            actor=Actor.user(detected_by),
            subject_type="support_incident",
            subject_id=incident.id,
            after={"kind": kind, "signal": signal_code, "severity": severity},
        )
        return incident

    def record_disruption(
        self,
        *,
        booking_id: UUID | None,
        signal_code: str,
        source_ref: str,
        detected_by: UUID,
    ) -> SupportIncident:
        """Page staff urgently from a trusted signal; never message a customer."""

        if not signal_code.strip() or not source_ref.strip():
            raise SupportError("a disruption needs a signal code and source reference")
        return self._incident(
            booking_id=booking_id,
            kind="disruption",
            signal_code=signal_code.strip(),
            source_ref=source_ref.strip(),
            severity="urgent",
            detected_by=detected_by,
            task_title=f"Urgent disruption needs a human: {signal_code.strip()[:80]}",
            assignee_role="owner",
            priority="urgent",
        )

    def record_complaint(
        self,
        *,
        booking_id: UUID | None,
        text: str,
        source_ref: str,
        detected_by: UUID,
    ) -> SupportIncident | None:
        """Store codes only and escalate to a human; the text is not persisted."""

        codes = detect_complaint(text)
        if not codes:
            return None
        return self._incident(
            booking_id=booking_id,
            kind="complaint",
            signal_code=",".join(codes),
            source_ref=source_ref,
            severity="high",
            detected_by=detected_by,
            task_title="Complaint needs a human response",
            assignee_role="owner",
            priority="high",
        )

    def request_reply(
        self,
        *,
        booking_id: UUID,
        inquiry_id: UUID,
        channel: str,
        body: str,
        requested_by: UUID,
    ) -> MessageDraft:
        """Create an encrypted draft behind a support.faq approval; send nothing."""

        if not body.strip():
            raise SupportError("a reply draft must not be blank")
        if channel not in ("whatsapp", "email", "sms", "phone", "web_form"):
            raise SupportError("unsupported reply channel")
        submission = self._approvals.submit(
            self._db,
            action_type="support.faq",
            subject_type="booking",
            subject_id=booking_id,
            proposed={"booking_id": str(booking_id), "channel": channel, "body": body.strip()},
            requested_by=requested_by,
            value_paise=0,
            tenant_id=self._tenant_id,
        )
        draft = MessageDraft(
            tenant_id=self._tenant_id,
            inquiry_id=inquiry_id,
            conversation_id=None,
            channel=channel,
            body=body.strip(),
            kind="sales_reply",
            status="draft",
            approval_id=submission.approval.id if submission.approval else None,
            created_by=requested_by,
        )
        self._db.add(draft)
        self._db.flush()
        self._audit.record(
            self._db,
            action="support.reply_requested",
            actor=Actor.user(requested_by),
            subject_type="booking",
            subject_id=booking_id,
            after={
                "channel": channel,
                "approval_id": str(draft.approval_id) if draft.approval_id else None,
            },
        )
        return draft


__all__ = [
    "FALLBACK",
    "SupportAnswer",
    "SupportConfigError",
    "SupportError",
    "SupportService",
    "compute_charge",
    "detect_complaint",
    "ground_answer",
    "normalize_question",
]
