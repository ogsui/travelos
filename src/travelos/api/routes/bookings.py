"""Booking API: human confirmation, revalidation, hold/ticket and records.

Every route is read-only with respect to money: supplier funding is recorded
after a human paid it elsewhere, and no send action exists.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from travelos.api.deps import AuthContext, get_audit_writer, get_db, require
from travelos.booking.adapter import MockBookingAdapter
from travelos.booking.models import Booking
from travelos.booking.service import (
    BookingConfigError,
    BookingConfirmationError,
    BookingError,
    BookingNotFoundError,
    BookingService,
)
from travelos.core.audit import AuditWriter
from travelos.security.permissions import Permission

router = APIRouter(prefix="/bookings", tags=["bookings"])


class CreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    quote_id: UUID
    supplier: Annotated[str, Field(min_length=1, max_length=120)]
    offer_id: Annotated[str, Field(min_length=1, max_length=200)]
    traveller_count: Annotated[int, Field(ge=1)]


class RevalidateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    current_total_paise: Annotated[int, Field(ge=0)]
    tolerance_paise: int | None = None


class KeyIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    idempotency_key: Annotated[str, Field(min_length=8, max_length=200)]


class DocumentsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ticket_ref: Annotated[str, Field(min_length=1, max_length=200)]
    voucher_ref: Annotated[str, Field(min_length=1, max_length=200)]


class SupplierPaymentIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    amount_paise: Annotated[int, Field(gt=0)]
    currency: Annotated[str, Field(min_length=3, max_length=3)]
    reference: Annotated[str, Field(min_length=1, max_length=200)]


class BookingOut(BaseModel):
    id: UUID
    quote_id: UUID
    state: str
    supplier: str
    offer_id: str
    traveller_count: int
    total_paise: int
    currency: str
    hold_ref: str | None
    booking_ref: str | None
    ticket_ref: str | None
    voucher_ref: str | None
    confirmed_by: UUID | None
    confirmed_at: datetime | None

    @classmethod
    def from_model(cls, row: object) -> BookingOut:
        return cls.model_validate(row, from_attributes=True)


class ResultOut(BaseModel):
    result: dict[str, object]


class PaymentOut(BaseModel):
    id: UUID
    booking_id: UUID
    supplier: str
    amount_paise: int
    currency: str
    reference: str
    recorded_by: UUID | None

    @classmethod
    def from_model(cls, row: object) -> PaymentOut:
        return cls.model_validate(row, from_attributes=True)


def _service(db: Session, auth: AuthContext, audit: AuditWriter | None = None) -> BookingService:
    return BookingService(
        db,
        tenant_id=auth.user.tenant_id,
        audit=audit,
    )


def _error(exc: BookingError) -> HTTPException:
    if isinstance(exc, BookingNotFoundError):
        code, http = "booking_not_found", status.HTTP_404_NOT_FOUND
    elif isinstance(exc, BookingConfigError):
        code, http = "booking_needs_config", status.HTTP_409_CONFLICT
    elif isinstance(exc, BookingConfirmationError):
        code, http = "human_confirmation_required", status.HTTP_409_CONFLICT
    else:
        code, http = "booking_state_conflict", status.HTTP_409_CONFLICT
    return HTTPException(status_code=http, detail=code)


@router.post("", response_model=BookingOut)
def create_booking(
    payload: CreateIn,
    auth: Annotated[AuthContext, Depends(require(Permission.CRM_WRITE))],
    db: Annotated[Session, Depends(get_db)],
    audit: Annotated[AuditWriter, Depends(get_audit_writer)],
) -> BookingOut:
    target = _service(db, auth, audit)
    try:
        row = target.create(
            quote_id=payload.quote_id,
            supplier=payload.supplier,
            offer_id=payload.offer_id,
            traveller_count=payload.traveller_count,
            requested_by=auth.user.id,
        )
    except BookingError as exc:
        raise _error(exc) from exc
    db.commit()
    return BookingOut.from_model(row)


@router.get("", response_model=list[BookingOut])
def list_bookings(
    auth: Annotated[AuthContext, Depends(require(Permission.CRM_READ))],
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> list[BookingOut]:
    """Read-only booking list for the operations dashboard."""

    rows = (
        db.execute(
            select(Booking)
            .where(Booking.tenant_id == auth.user.tenant_id)
            .order_by(Booking.created_at.desc(), Booking.id.desc())
            .limit(limit)
        )
        .scalars()
        .all()
    )
    return [BookingOut.from_model(row) for row in rows]


@router.get("/{booking_id}", response_model=BookingOut)
def get_booking(
    booking_id: UUID,
    auth: Annotated[AuthContext, Depends(require(Permission.CRM_READ))],
    db: Annotated[Session, Depends(get_db)],
) -> BookingOut:
    try:
        return BookingOut.from_model(_service(db, auth).booking(booking_id))
    except BookingError as exc:
        raise _error(exc) from exc


@router.post("/{booking_id}/confirm", response_model=BookingOut)
def confirm_booking(
    booking_id: UUID,
    auth: Annotated[AuthContext, Depends(require(Permission.CRM_WRITE))],
    db: Annotated[Session, Depends(get_db)],
    audit: Annotated[AuditWriter, Depends(get_audit_writer)],
) -> BookingOut:
    """A signed-in person confirms; no approval flag or client input can do it."""

    try:
        row = _service(db, auth, audit).confirm(booking_id, confirmed_by=auth.user.id)
    except BookingError as exc:
        raise _error(exc) from exc
    db.commit()
    return BookingOut.from_model(row)


@router.post("/{booking_id}/revalidate", response_model=BookingOut)
def revalidate_booking(
    booking_id: UUID,
    payload: RevalidateIn,
    auth: Annotated[AuthContext, Depends(require(Permission.CRM_WRITE))],
    db: Annotated[Session, Depends(get_db)],
    audit: Annotated[AuditWriter, Depends(get_audit_writer)],
) -> BookingOut:
    try:
        row = _service(db, auth, audit).revalidate(
            booking_id,
            current_total_paise=payload.current_total_paise,
            tolerance_paise=payload.tolerance_paise,
        )
    except BookingError as exc:
        raise _error(exc) from exc
    db.commit()
    return BookingOut.from_model(row)


@router.post("/{booking_id}/hold", response_model=ResultOut)
def hold_booking(
    booking_id: UUID,
    payload: KeyIn,
    auth: Annotated[AuthContext, Depends(require(Permission.CRM_WRITE))],
    db: Annotated[Session, Depends(get_db)],
    audit: Annotated[AuditWriter, Depends(get_audit_writer)],
) -> ResultOut:
    try:
        result = _service(db, auth, audit).hold(
            booking_id, adapter=MockBookingAdapter(), idempotency_key=payload.idempotency_key
        )
    except BookingError as exc:
        raise _error(exc) from exc
    db.commit()
    return ResultOut(result=result)


@router.post("/{booking_id}/ticket", response_model=ResultOut)
def ticket_booking(
    booking_id: UUID,
    payload: KeyIn,
    auth: Annotated[AuthContext, Depends(require(Permission.CRM_WRITE))],
    db: Annotated[Session, Depends(get_db)],
    audit: Annotated[AuditWriter, Depends(get_audit_writer)],
) -> ResultOut:
    try:
        result = _service(db, auth, audit).ticket(
            booking_id, adapter=MockBookingAdapter(), idempotency_key=payload.idempotency_key
        )
    except BookingError as exc:
        raise _error(exc) from exc
    db.commit()
    return ResultOut(result=result)


@router.post("/{booking_id}/documents", response_model=BookingOut)
def attach_documents(
    booking_id: UUID,
    payload: DocumentsIn,
    auth: Annotated[AuthContext, Depends(require(Permission.CRM_WRITE))],
    db: Annotated[Session, Depends(get_db)],
    audit: Annotated[AuditWriter, Depends(get_audit_writer)],
) -> BookingOut:
    try:
        row = _service(db, auth, audit).attach_documents(
            booking_id,
            ticket_ref=payload.ticket_ref,
            voucher_ref=payload.voucher_ref,
            recorded_by=auth.user.id,
        )
    except BookingError as exc:
        raise _error(exc) from exc
    db.commit()
    return BookingOut.from_model(row)


@router.post("/{booking_id}/supplier-payments", response_model=PaymentOut)
def record_supplier_payment(
    booking_id: UUID,
    payload: SupplierPaymentIn,
    auth: Annotated[AuthContext, Depends(require(Permission.CRM_WRITE))],
    db: Annotated[Session, Depends(get_db)],
    audit: Annotated[AuditWriter, Depends(get_audit_writer)],
) -> PaymentOut:
    try:
        row = _service(db, auth, audit).record_supplier_payment(
            booking_id,
            amount_paise=payload.amount_paise,
            currency=payload.currency,
            reference=payload.reference,
            recorded_by=auth.user.id,
        )
    except BookingError as exc:
        raise _error(exc) from exc
    db.commit()
    return PaymentOut.from_model(row)


__all__ = ["router"]
