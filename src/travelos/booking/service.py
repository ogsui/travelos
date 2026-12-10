"""Booking orchestration: LOCKED human confirmation, tolerance checks, idempotency.

The simulator is the only supplier used here. No real booking, ticketing or
supplier payment is performed. A missing tolerance or confirmation fails closed.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Protocol
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from travelos.booking.models import Booking, BookingAttempt, BookingState
from travelos.core.audit import Actor, AuditWriter
from travelos.core.db import DEFAULT_TENANT_ID
from travelos.core.models import HumanTask
from travelos.quotes.store import QuoteStore
from travelos.suppliers.models import BookingRequest, HoldRequest
from travelos.workflow.service import WorkflowService


class BookingError(Exception):
    """Base class for expected booking failures."""


class BookingNotFoundError(BookingError):
    pass


class BookingStateError(BookingError):
    pass


class BookingConfigError(BookingError):
    """Owner configuration is missing; fail closed with NEEDS_CONFIG."""


class BookingConfirmationError(BookingError):
    """The LOCKED human confirmation is missing."""


class SupplierPort(Protocol):
    """The subset of SupplierAdapter used by the orchestrator."""

    def hold(self, request: HoldRequest) -> Any: ...

    def book(self, request: BookingRequest) -> Any: ...


class BookingService:
    def __init__(
        self,
        db: Session,
        *,
        tenant_id: UUID = DEFAULT_TENANT_ID,
        audit: AuditWriter | None = None,
        workflow: WorkflowService | None = None,
    ) -> None:
        self._db = db
        self._tenant_id = tenant_id
        self._audit = audit or AuditWriter()
        self._workflow = workflow or WorkflowService(audit=self._audit)

    def booking(self, booking_id: UUID) -> Booking:
        row = (
            self._db.execute(
                select(Booking).where(
                    Booking.id == booking_id, Booking.tenant_id == self._tenant_id
                )
            )
            .scalars()
            .first()
        )
        if row is None:
            raise BookingNotFoundError(str(booking_id))
        return row

    def create(
        self,
        *,
        quote_id: UUID,
        supplier: str,
        offer_id: str,
        traveller_count: int,
        requested_by: UUID,
    ) -> Booking:
        if traveller_count < 1:
            raise BookingStateError("traveller_count must be at least 1")
        revision = QuoteStore(self._db, tenant_id=self._tenant_id).load(quote_id).current
        row = Booking(
            tenant_id=self._tenant_id,
            quote_id=quote_id,
            revision_number=revision.number,
            supplier=supplier,
            offer_id=offer_id,
            traveller_count=traveller_count,
            total_paise=revision.total.paise,
            currency=revision.total.currency,
            state=BookingState.PENDING_CONFIRMATION.value,
        )
        self._db.add(row)
        self._db.flush()
        self._audit.record(
            self._db,
            action="booking.created",
            actor=Actor.user(requested_by),
            subject_type="booking",
            subject_id=row.id,
            after={"quote_id": str(quote_id), "state": row.state},
        )
        return row

    def confirm(
        self, booking_id: UUID, *, confirmed_by: UUID, now: datetime | None = None
    ) -> Booking:
        """The one LOCKED human step; no code path can fabricate it."""

        row = self.booking(booking_id)
        if row.state != BookingState.PENDING_CONFIRMATION.value:
            raise BookingStateError(f"booking is {row.state}, not PENDING_CONFIRMATION")
        instant = now or datetime.now(UTC)
        row.confirmed_by = confirmed_by
        row.confirmed_at = instant
        self._transition(row, "confirm", {"human_confirmed": True})
        row.state = BookingState.REVALIDATING.value
        self._db.flush()
        self._audit.record(
            self._db,
            action="booking.human_confirmed",
            actor=Actor.user(confirmed_by),
            subject_type="booking",
            subject_id=row.id,
            after={"confirmed_at": instant.isoformat()},
        )
        return row

    def revalidate(
        self,
        booking_id: UUID,
        *,
        current_total_paise: int,
        tolerance_paise: int | None,
        now: datetime | None = None,
    ) -> Booking:
        """Block and escalate when the quote moved beyond the owner tolerance."""

        if tolerance_paise is None:
            raise BookingConfigError("NEEDS_CONFIG: a price tolerance is required")
        if tolerance_paise < 0:
            raise BookingConfigError("price tolerance must be non-negative")
        row = self.booking(booking_id)
        if row.state != BookingState.REVALIDATING.value:
            raise BookingStateError(f"booking is {row.state}, not REVALIDATING")
        delta = current_total_paise - row.total_paise
        if abs(delta) > tolerance_paise:
            existing = (
                self._db.execute(
                    select(HumanTask.id).where(
                        HumanTask.tenant_id == self._tenant_id,
                        HumanTask.task_type == "booking.price_moved",
                        HumanTask.subject_id == row.id,
                        HumanTask.status.in_(("open", "in_progress")),
                    )
                )
                .scalars()
                .first()
            )
            if existing is None:
                self._db.add(
                    HumanTask(
                        tenant_id=self._tenant_id,
                        task_type="booking.price_moved",
                        subject_type="booking",
                        subject_id=row.id,
                        title=f"Price moved beyond tolerance for booking {row.id}",
                        assignee_role="owner",
                        priority="high",
                        status="open",
                    )
                )
            self._db.flush()
            self._audit.record(
                self._db,
                action="booking.revalidation_blocked",
                actor=Actor.system(),
                subject_type="booking",
                subject_id=row.id,
                after={"delta_paise": delta, "tolerance_paise": tolerance_paise},
            )
            return row

        self._transition(row, "revalidated")
        row.state = BookingState.HELD.value
        self._db.flush()
        self._audit.record(
            self._db,
            action="booking.revalidated",
            actor=Actor.system(),
            subject_type="booking",
            subject_id=row.id,
            after={"delta_paise": delta, "tolerance_paise": tolerance_paise},
        )
        return row

    def _attempt(self, row: Booking, operation: str, key: str) -> dict[str, Any] | None:
        stored = (
            self._db.execute(
                select(BookingAttempt).where(
                    BookingAttempt.tenant_id == self._tenant_id,
                    BookingAttempt.booking_id == row.id,
                    BookingAttempt.operation == operation,
                    BookingAttempt.key == key,
                )
            )
            .scalars()
            .first()
        )
        return stored.result if stored is not None else None

    def _store_attempt(
        self, row: Booking, operation: str, key: str, result: dict[str, Any]
    ) -> None:
        self._db.add(
            BookingAttempt(
                tenant_id=self._tenant_id,
                booking_id=row.id,
                operation=operation,
                key=key,
                result=result,
            )
        )
        self._db.flush()

    def _transition(
        self, row: Booking, trigger: str, context: dict[str, object] | None = None
    ) -> None:
        self._workflow.apply(
            self._db,
            machine="booking",
            subject_type="booking",
            subject_id=row.id,
            state=row.state,
            trigger=trigger,
            context=context,
            tenant_id=self._tenant_id,
        )

    def hold(
        self, booking_id: UUID, *, adapter: SupplierPort, idempotency_key: str
    ) -> dict[str, Any]:
        row = self.booking(booking_id)
        if row.state != BookingState.HELD.value:
            raise BookingStateError(f"booking is {row.state}, not HELD")
        previous = self._attempt(row, "hold", idempotency_key)
        if previous is not None:
            return previous
        hold = adapter.hold(
            HoldRequest(
                offer_id=row.offer_id,
                traveller_count=row.traveller_count,
                idempotency_key=idempotency_key,
            )
        )
        result = {
            "hold_id": hold.hold_id,
            "supplier": hold.supplier,
            "offer_id": hold.offer.offer_id,
            "expires_at": hold.expires_at.isoformat() if hold.expires_at else None,
        }
        self._store_attempt(row, "hold", idempotency_key, result)
        row.hold_ref = hold.hold_id
        row.hold_expires_at = hold.expires_at
        self._db.flush()
        return result

    def ticket(
        self, booking_id: UUID, *, adapter: SupplierPort, idempotency_key: str
    ) -> dict[str, Any]:
        row = self.booking(booking_id)
        if row.confirmed_by is None or row.confirmed_at is None:
            raise BookingConfirmationError("ticketing needs a recorded human confirmation")
        if row.hold_ref is None:
            raise BookingStateError("ticketing needs an active hold")
        previous = self._attempt(row, "ticket", idempotency_key)
        if previous is not None:
            return previous
        if row.state == BookingState.HELD.value:
            self._transition(row, "ticket")
            row.state = BookingState.TICKETING.value
            self._db.flush()
        booked = adapter.book(BookingRequest(hold_id=row.hold_ref, idempotency_key=idempotency_key))
        result = {
            "booking_ref": booked.booking_ref,
            "hold_id": booked.hold_id,
            "supplier": booked.supplier,
            "state": booked.state,
        }
        self._store_attempt(row, "ticket", idempotency_key, result)
        row.booking_ref = booked.booking_ref
        self._transition(row, "confirm")
        row.state = BookingState.CONFIRMED.value
        self._db.flush()
        return result


__all__ = [
    "BookingConfigError",
    "BookingConfirmationError",
    "BookingError",
    "BookingNotFoundError",
    "BookingService",
    "BookingStateError",
    "SupplierPort",
]
