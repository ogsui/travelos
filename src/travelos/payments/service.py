"""Payment schedules, approval-gated mock links and signed webhook recording.

No money moves here. Link creation goes through the approval matrix, and the
only gateway is an in-memory mock. Webhooks are verified over the raw body and
recorded idempotently; late or duplicate events never regress a link's state.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from travelos.approval.errors import ApprovalError
from travelos.approval.service import ApprovalService
from travelos.core.audit import Actor, AuditWriter
from travelos.core.db import DEFAULT_TENANT_ID
from travelos.payments.adapter import MockGateway, verify_signature
from travelos.payments.models import (
    EventDecision,
    LinkStatus,
    PaymentEvent,
    PaymentLink,
    PaymentSchedule,
    ScheduleStatus,
)
from travelos.quotes.store import QuoteStore

_APPROVAL_ACTION = "payment.create_link"


class PaymentError(Exception):
    """Base class for expected payment failures."""


class PaymentNotFoundError(PaymentError):
    pass


class PaymentValidationError(PaymentError):
    pass


class PaymentPolicyError(PaymentError):
    pass


@dataclass(frozen=True, slots=True)
class ScheduleItem:
    label: str
    amount_paise: int
    due_at: datetime | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "label": self.label,
            "amount_paise": self.amount_paise,
            "due_at": self.due_at.isoformat() if self.due_at is not None else None,
        }


@dataclass(frozen=True, slots=True)
class WebhookOutcome:
    link_id: UUID
    event_id: str
    decision: EventDecision
    status: str


class PaymentService:
    def __init__(
        self,
        db: Session,
        *,
        tenant_id: UUID = DEFAULT_TENANT_ID,
        audit: AuditWriter | None = None,
        approvals: ApprovalService | None = None,
        gateway: MockGateway | None = None,
    ) -> None:
        self._db = db
        self._tenant_id = tenant_id
        self._audit = audit or AuditWriter()
        self._approvals = approvals or ApprovalService()
        self._gateway = gateway or MockGateway()

    # ------------------------------------------------------------------

    def schedule(self, schedule_id: UUID) -> PaymentSchedule:
        row = (
            self._db.execute(
                select(PaymentSchedule).where(
                    PaymentSchedule.id == schedule_id,
                    PaymentSchedule.tenant_id == self._tenant_id,
                )
            )
            .scalars()
            .first()
        )
        if row is None:
            raise PaymentNotFoundError(str(schedule_id))
        return row

    def link(self, link_id: UUID) -> PaymentLink:
        row = (
            self._db.execute(
                select(PaymentLink).where(
                    PaymentLink.id == link_id,
                    PaymentLink.tenant_id == self._tenant_id,
                )
            )
            .scalars()
            .first()
        )
        if row is None:
            raise PaymentNotFoundError(str(link_id))
        return row

    def create_schedule(
        self,
        *,
        quote_id: UUID,
        items: tuple[ScheduleItem, ...],
        requested_by: UUID,
        now: datetime | None = None,
    ) -> PaymentSchedule:
        """Store an instalment plan whose paise add up to the quoted total."""

        if not items:
            raise PaymentValidationError("a payment schedule needs at least one instalment")
        for item in items:
            if not item.label.strip() or len(item.label) > 120:
                raise PaymentValidationError("instalment labels must be 1-120 characters")
            if isinstance(item.amount_paise, bool) or not isinstance(item.amount_paise, int):
                raise PaymentValidationError("instalment amounts must be integer paise")
            if item.amount_paise <= 0:
                raise PaymentValidationError("instalment amounts must be positive")
        total = sum(item.amount_paise for item in items)
        revision = QuoteStore(self._db, tenant_id=self._tenant_id).load(quote_id).current
        if total != revision.total.paise:
            raise PaymentValidationError(
                f"schedule total {total} does not match the quote total {revision.total.paise}"
            )
        row = PaymentSchedule(
            tenant_id=self._tenant_id,
            quote_id=quote_id,
            currency=revision.total.currency,
            total_paise=total,
            items=[item.to_dict() for item in items],
            status=ScheduleStatus.DRAFT.value,
            created_by=requested_by,
        )
        self._db.add(row)
        self._db.flush()
        self._audit.record(
            self._db,
            action="payment.schedule.created",
            actor=Actor.user(requested_by),
            subject_type="payment_schedule",
            subject_id=row.id,
            after={"quote_id": str(quote_id), "total_paise": total, "items": len(items)},
        )
        return row

    def request_link(
        self,
        *,
        schedule_id: UUID,
        requested_by: UUID,
        now: datetime | None = None,
    ) -> PaymentLink:
        """Ask the approval layer before creating a hosted link, never send."""

        schedule = self.schedule(schedule_id)
        if schedule.status != ScheduleStatus.DRAFT.value:
            raise PaymentValidationError("this schedule has already requested a link")
        instant = now or datetime.now(UTC)
        try:
            submission = self._approvals.submit(
                self._db,
                action_type=_APPROVAL_ACTION,
                subject_type="payment_schedule",
                subject_id=schedule.id,
                proposed={
                    "schedule_id": str(schedule.id),
                    "total_paise": schedule.total_paise,
                    "currency": schedule.currency,
                    "gateway": self._gateway.name,
                    "items": len(schedule.items),
                },
                value_paise=schedule.total_paise,
                requested_by=requested_by,
                tenant_id=self._tenant_id,
            )
        except ApprovalError as exc:
            raise PaymentPolicyError(str(exc)) from exc

        approved = submission.decision.decision.value == "auto"
        hosted = (
            self._gateway.create_link(
                schedule_id=str(schedule.id),
                total_paise=schedule.total_paise,
                currency=schedule.currency,
                expires_at=instant + timedelta(hours=24),
            )
            if approved
            else None
        )
        link = PaymentLink(
            tenant_id=self._tenant_id,
            schedule_id=schedule.id,
            approval_id=submission.approval.id if submission.approval is not None else None,
            gateway_ref=hosted.gateway_ref if hosted else f"pending-{schedule.id}",
            status=LinkStatus.CREATED.value if hosted else LinkStatus.PENDING_APPROVAL.value,
            url=hosted.url if hosted else None,
            expires_at=hosted.expires_at if hosted else None,
        )
        self._db.add(link)
        schedule.status = ScheduleStatus.LINK_REQUESTED.value
        self._db.flush()
        self._audit.record(
            self._db,
            action="payment.link.requested",
            actor=Actor.user(requested_by),
            subject_type="payment_link",
            subject_id=link.id,
            after={
                "schedule_id": str(schedule.id),
                "status": link.status,
                "approval_id": str(link.approval_id) if link.approval_id else None,
            },
        )
        return link

    def record_webhook(
        self,
        *,
        raw: bytes,
        signature: str,
        secret: str,
        now: datetime | None = None,
    ) -> WebhookOutcome:
        """Verify, de-duplicate and apply a gateway event without regressing."""

        verify_signature(raw, signature, secret)
        event = self._gateway.parse_webhook(raw)
        link = (
            self._db.execute(
                select(PaymentLink).where(
                    PaymentLink.tenant_id == self._tenant_id,
                    PaymentLink.gateway_ref == event.gateway_ref,
                )
            )
            .scalars()
            .first()
        )
        if link is None:
            raise PaymentNotFoundError(f"no payment link for gateway ref {event.gateway_ref!r}")

        existing = (
            self._db.execute(
                select(PaymentEvent).where(
                    PaymentEvent.tenant_id == self._tenant_id,
                    PaymentEvent.event_id == event.event_id,
                )
            )
            .scalars()
            .first()
        )
        instant = now or datetime.now(UTC)
        if existing is not None:
            return WebhookOutcome(link.id, event.event_id, EventDecision.DUPLICATE, link.status)

        latest = (
            self._db.execute(
                select(PaymentEvent.occurred_at)
                .where(
                    PaymentEvent.tenant_id == self._tenant_id,
                    PaymentEvent.link_id == link.id,
                    PaymentEvent.decision == EventDecision.APPLIED.value,
                )
                .order_by(PaymentEvent.occurred_at.desc())
                .limit(1)
            )
            .scalars()
            .first()
        )
        late = latest is not None and event.occurred_at < latest
        decision = EventDecision.LATE if late else EventDecision.APPLIED
        if not late:
            link.status = event.status
        self._db.add(
            PaymentEvent(
                tenant_id=self._tenant_id,
                link_id=link.id,
                event_id=event.event_id,
                status=event.status,
                occurred_at=event.occurred_at,
                payload_hash=event.payload_hash,
                decision=decision.value,
            )
        )
        self._db.flush()
        self._audit.record(
            self._db,
            action="payment.webhook.recorded",
            actor=Actor.system(),
            subject_type="payment_link",
            subject_id=link.id,
            after={
                "event_id": event.event_id,
                "decision": decision.value,
                "status": event.status,
                "received_at": instant.isoformat(),
            },
        )
        return WebhookOutcome(link.id, event.event_id, decision, link.status)


__all__ = [
    "PaymentError",
    "PaymentNotFoundError",
    "PaymentPolicyError",
    "PaymentService",
    "PaymentValidationError",
    "ScheduleItem",
    "WebhookOutcome",
]
