"""Payment API: schedules, approval-gated mock links, webhooks and refunds.

Mutations need billing permissions; the webhook is public but HMAC-authenticated.
The system never sends money or messages from these routes.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from travelos.api.deps import (
    AuthContext,
    get_app_settings,
    get_approval_service,
    get_audit_writer,
    get_db,
    require,
)
from travelos.approval.service import ApprovalService
from travelos.core.audit import AuditWriter
from travelos.core.config import Settings
from travelos.payments.service import (
    PaymentError,
    PaymentNotFoundError,
    PaymentPolicyError,
    PaymentService,
    PaymentValidationError,
    ScheduleItem,
)
from travelos.security.permissions import Permission

router = APIRouter(prefix="/payments", tags=["payments"])

ReasonCode = Literal["customer_request", "duplicate_charge", "cancelled_trip"]


class ScheduleItemIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: Annotated[str, Field(min_length=1, max_length=120)]
    amount_paise: Annotated[int, Field(gt=0)]
    due_at: datetime | None = None


class ScheduleIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    quote_id: UUID
    items: Annotated[tuple[ScheduleItemIn, ...], Field(min_length=1)]


class ScheduleOut(BaseModel):
    id: UUID
    quote_id: UUID
    currency: str
    total_paise: int
    status: str
    items: list[dict[str, object]]


class LinkIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schedule_id: UUID


class LinkOut(BaseModel):
    id: UUID
    schedule_id: UUID
    approval_id: UUID | None
    gateway_ref: str
    status: str
    url: str | None
    expires_at: datetime | None


class RefundIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    link_id: UUID
    amount_paise: Annotated[int, Field(gt=0)]
    reason_code: ReasonCode


class RefundOut(BaseModel):
    id: UUID
    link_id: UUID
    amount_paise: int
    currency: str
    reason_code: str
    status: str
    requested_by: UUID | None
    executed_by: UUID | None
    executed_at: datetime | None


class WebhookOut(BaseModel):
    event_id: str
    decision: str
    status: str


def _http_error(exc: Exception) -> HTTPException:
    if isinstance(exc, PaymentNotFoundError):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="payment_not_found")
    if isinstance(exc, (PaymentValidationError, ValueError)):
        return HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="invalid_payment_request"
        )
    if isinstance(exc, PaymentPolicyError):
        return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="payment_policy_denied")
    return HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="payment_error")


def _service(
    db: Session,
    auth: AuthContext,
    audit: AuditWriter | None = None,
    approvals: ApprovalService | None = None,
) -> PaymentService:
    return PaymentService(
        db,
        tenant_id=auth.user.tenant_id,
        audit=audit,
        approvals=approvals,
    )


@router.post("/schedules", response_model=ScheduleOut)
def create_schedule(
    payload: ScheduleIn,
    auth: Annotated[AuthContext, Depends(require(Permission.BILLING_WRITE))],
    db: Annotated[Session, Depends(get_db)],
    audit: Annotated[AuditWriter, Depends(get_audit_writer)],
) -> ScheduleOut:
    target = _service(db, auth, audit)
    try:
        row = target.create_schedule(
            quote_id=payload.quote_id,
            items=tuple(
                ScheduleItem(item.label, item.amount_paise, item.due_at) for item in payload.items
            ),
            requested_by=auth.user.id,
        )
    except PaymentError as exc:
        raise _http_error(exc) from exc
    db.commit()
    return ScheduleOut.model_validate(row, from_attributes=True)


@router.post("/links", response_model=LinkOut)
def request_link(
    payload: LinkIn,
    auth: Annotated[AuthContext, Depends(require(Permission.BILLING_WRITE))],
    db: Annotated[Session, Depends(get_db)],
    audit: Annotated[AuditWriter, Depends(get_audit_writer)],
    approvals: Annotated[ApprovalService, Depends(get_approval_service)],
) -> LinkOut:
    target = _service(db, auth, audit, approvals)
    try:
        row = target.request_link(schedule_id=payload.schedule_id, requested_by=auth.user.id)
    except PaymentError as exc:
        raise _http_error(exc) from exc
    db.commit()
    return LinkOut.model_validate(row, from_attributes=True)


@router.get("/links/{link_id}", response_model=LinkOut)
def get_link(
    link_id: UUID,
    auth: Annotated[AuthContext, Depends(require(Permission.BILLING_READ))],
    db: Annotated[Session, Depends(get_db)],
) -> LinkOut:
    try:
        return LinkOut.model_validate(_service(db, auth).link(link_id), from_attributes=True)
    except PaymentError as exc:
        raise _http_error(exc) from exc


@router.post("/webhook", response_model=WebhookOut)
async def payment_webhook(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    audit: Annotated[AuditWriter, Depends(get_audit_writer)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> WebhookOut:
    secret = settings.payment_webhook_secret
    if secret is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="payment_webhook_not_configured",
        )
    raw = await request.body()
    signature = request.headers.get("X-Payment-Signature", "")
    target = PaymentService(db, audit=audit)
    try:
        outcome = target.record_webhook(
            raw=raw, signature=signature, secret=secret.get_secret_value()
        )
    except (ValueError, PaymentError) as exc:
        raise _http_error(exc) from exc
    db.commit()
    return WebhookOut(
        event_id=outcome.event_id, decision=outcome.decision.value, status=outcome.status
    )


@router.post("/refunds", response_model=RefundOut)
def request_refund(
    payload: RefundIn,
    auth: Annotated[AuthContext, Depends(require(Permission.BILLING_WRITE))],
    db: Annotated[Session, Depends(get_db)],
    audit: Annotated[AuditWriter, Depends(get_audit_writer)],
) -> RefundOut:
    target = _service(db, auth, audit)
    try:
        row = target.request_refund(
            link_id=payload.link_id,
            amount_paise=payload.amount_paise,
            reason_code=payload.reason_code,
            requested_by=auth.user.id,
        )
    except PaymentError as exc:
        raise _http_error(exc) from exc
    db.commit()
    return RefundOut.model_validate(row, from_attributes=True)


@router.post("/refunds/{refund_id}/executed", response_model=RefundOut)
def mark_refund_executed(
    refund_id: UUID,
    auth: Annotated[AuthContext, Depends(require(Permission.BILLING_WRITE))],
    db: Annotated[Session, Depends(get_db)],
    audit: Annotated[AuditWriter, Depends(get_audit_writer)],
) -> RefundOut:
    target = _service(db, auth, audit)
    try:
        row = target.mark_refund_executed(refund_id=refund_id, executed_by=auth.user.id)
    except PaymentError as exc:
        raise _http_error(exc) from exc
    db.commit()
    return RefundOut.model_validate(row, from_attributes=True)


@router.get("/refunds", response_model=list[RefundOut])
def list_refunds(
    auth: Annotated[AuthContext, Depends(require(Permission.BILLING_READ))],
    db: Annotated[Session, Depends(get_db)],
    link_id: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[RefundOut]:
    from sqlalchemy import select

    from travelos.payments.models import RefundRequest

    statement = select(RefundRequest).where(RefundRequest.tenant_id == auth.user.tenant_id)
    if link_id is not None:
        statement = statement.where(RefundRequest.link_id == link_id)
    rows = list(db.execute(statement.limit(limit)).scalars())
    return [RefundOut.model_validate(row, from_attributes=True) for row in rows]
