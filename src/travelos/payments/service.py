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
from travelos.core.models import HumanTask
from travelos.payments.adapter import MockGateway, verify_signature
from travelos.payments.models import (
    EventDecision,
    LinkStatus,
    PaymentEvent,
    PaymentLink,
    PaymentSchedule,
    RefundRequest,
    RefundStatus,
    ScheduleStatus,
)
from travelos.quotes.store import QuoteStore

_APPROVAL_ACTION = "payment.create_link"


@dataclass(frozen=True, slots=True)
class ReconciliationReport:
    stale_links: int
    pending_refunds: int
    task_ids: tuple[UUID, ...]

    def to_dict(self) -> dict[str, object]:
        return {
            "stale_links": self.stale_links,
            "pending_refunds": self.pending_refunds,
            "task_ids": [str(item) for item in self.task_ids],
        }


_REFUND_REASONS = frozenset({"customer_request", "duplicate_charge", "cancelled_trip"})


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

    # ------------------------------------------------------------------

    def refund_request(self, refund_id: UUID) -> RefundRequest:
        row = (
            self._db.execute(
                select(RefundRequest).where(
                    RefundRequest.id == refund_id,
                    RefundRequest.tenant_id == self._tenant_id,
                )
            )
            .scalars()
            .first()
        )
        if row is None:
            raise PaymentNotFoundError(str(refund_id))
        return row

    def request_refund(
        self,
        *,
        link_id: UUID,
        amount_paise: int,
        reason_code: str,
        requested_by: UUID,
        now: datetime | None = None,
    ) -> RefundRequest:
        """Record a refund request. The refund itself is done by a human."""

        link = self.link(link_id)
        if link.status != LinkStatus.PAID.value:
            raise PaymentValidationError("only a paid link can have a refund request")
        if isinstance(amount_paise, bool) or not isinstance(amount_paise, int) or amount_paise <= 0:
            raise PaymentValidationError("refund amount must be positive integer paise")
        if reason_code not in _REFUND_REASONS:
            raise PaymentValidationError("unknown refund reason code")
        schedule = self.schedule(link.schedule_id)
        if amount_paise > schedule.total_paise:
            raise PaymentValidationError("refund exceeds the schedule total")
        existing = (
            self._db.execute(
                select(RefundRequest).where(
                    RefundRequest.tenant_id == self._tenant_id,
                    RefundRequest.link_id == link_id,
                    RefundRequest.status == RefundStatus.REQUESTED.value,
                )
            )
            .scalars()
            .first()
        )
        if existing is not None:
            raise PaymentValidationError("a refund is already requested for this link")
        row = RefundRequest(
            tenant_id=self._tenant_id,
            link_id=link_id,
            amount_paise=amount_paise,
            currency=schedule.currency,
            reason_code=reason_code,
            status=RefundStatus.REQUESTED.value,
            requested_by=requested_by,
        )
        self._db.add(row)
        self._db.flush()
        self._audit.record(
            self._db,
            action="payment.refund.requested",
            actor=Actor.user(requested_by),
            subject_type="refund_request",
            subject_id=row.id,
            after={"link_id": str(link_id), "amount_paise": amount_paise, "reason": reason_code},
        )
        return row

    def mark_refund_executed(
        self, *, refund_id: UUID, executed_by: UUID, now: datetime | None = None
    ) -> RefundRequest:
        """Record that a human performed the refund outside TravelOS."""

        row = self.refund_request(refund_id)
        if row.status != RefundStatus.REQUESTED.value:
            raise PaymentValidationError("this refund is already recorded as executed")
        instant = now or datetime.now(UTC)
        row.status = RefundStatus.EXECUTED.value
        row.executed_by = executed_by
        row.executed_at = instant
        self._db.flush()
        self._audit.record(
            self._db,
            action="payment.refund.executed_recorded",
            actor=Actor.user(executed_by),
            subject_type="refund_request",
            subject_id=row.id,
            after={"link_id": str(row.link_id), "executed_at": instant.isoformat()},
        )
        return row

    def _open_task(self, task_type: str, subject_id: UUID) -> bool:
        return (
            self._db.execute(
                select(HumanTask.id).where(
                    HumanTask.tenant_id == self._tenant_id,
                    HumanTask.task_type == task_type,
                    HumanTask.subject_id == subject_id,
                    HumanTask.status.in_(("open", "in_progress")),
                )
            )
            .scalars()
            .first()
            is not None
        )

    def _task(self, *, task_type: str, subject_id: UUID, title: str) -> UUID:
        row = HumanTask(
            tenant_id=self._tenant_id,
            task_type=task_type,
            subject_type="payment_link"
            if task_type == "payment.reconciliation"
            else "payment_schedule",
            subject_id=subject_id,
            title=title[:200],
            assignee_role="accountant",
            priority="normal",
            status="open",
        )
        self._db.add(row)
        self._db.flush()
        return row.id

    def reconcile(
        self, *, now: datetime | None = None, lookback_hours: int = 24
    ) -> ReconciliationReport:
        """Flag stale links and unexecuted refunds for a human, idempotently."""

        instant = now or datetime.now(UTC)
        cutoff = instant - timedelta(hours=lookback_hours)
        stale = list(
            self._db.execute(
                select(PaymentLink).where(
                    PaymentLink.tenant_id == self._tenant_id,
                    PaymentLink.status == LinkStatus.CREATED.value,
                    PaymentLink.created_at < cutoff,
                )
            ).scalars()
        )
        refunds = list(
            self._db.execute(
                select(RefundRequest).where(
                    RefundRequest.tenant_id == self._tenant_id,
                    RefundRequest.status == RefundStatus.REQUESTED.value,
                    RefundRequest.created_at < cutoff,
                )
            ).scalars()
        )
        task_ids: list[UUID] = []
        for link in stale:
            if self._open_task("payment.reconciliation", link.id):
                continue
            task_ids.append(
                self._task(
                    task_type="payment.reconciliation",
                    subject_id=link.id,
                    title=f"Payment link needs reconciliation: {link.gateway_ref}",
                )
            )
        for refund in refunds:
            if self._open_task("payment.refund_execution", refund.id):
                continue
            task_ids.append(
                self._task(
                    task_type="payment.refund_execution",
                    subject_id=refund.id,
                    title=f"Refund request awaiting human execution: {refund.id}",
                )
            )
        self._audit.record(
            self._db,
            action="payment.reconciliation.run",
            actor=Actor.system(),
            after={
                "stale_links": len(stale),
                "pending_refunds": len(refunds),
                "tasks": len(task_ids),
            },
        )
        return ReconciliationReport(
            stale_links=len(stale), pending_refunds=len(refunds), task_ids=tuple(task_ids)
        )

    def reminders(self, *, now: datetime | None = None) -> int:
        """Create human tasks for due instalments; never send a reminder text."""

        instant = now or datetime.now(UTC)
        plans = list(
            self._db.execute(
                select(PaymentSchedule).where(
                    PaymentSchedule.tenant_id == self._tenant_id,
                    PaymentSchedule.status == ScheduleStatus.ACTIVE.value,
                )
            ).scalars()
        )
        created = 0
        for plan in plans:
            due = False
            for item in plan.items:
                raw = item.get("due_at")
                if not isinstance(raw, str):
                    continue
                try:
                    moment = datetime.fromisoformat(raw)
                except ValueError:
                    continue
                if moment <= instant:
                    due = True
                    break
            if due and not self._open_task("payment.reminder", plan.id):
                self._task(
                    task_type="payment.reminder",
                    subject_id=plan.id,
                    title=f"Payment reminder due for schedule {plan.id}",
                )
                created += 1
        return created


__all__ = [
    "PaymentError",
    "PaymentNotFoundError",
    "PaymentPolicyError",
    "PaymentService",
    "PaymentValidationError",
    "ReconciliationReport",
    "ScheduleItem",
    "WebhookOutcome",
]
