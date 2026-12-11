"""Invoice API (task 021b). Issues no tax filing and sends nothing."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from travelos.api.deps import AuthContext, get_audit_writer, get_db, require
from travelos.billing.service import BillingError, BillingService, LedgerLine
from travelos.core.audit import AuditWriter
from travelos.security.permissions import Permission

router = APIRouter(prefix="/billing", tags=["billing"])

Kind = Literal["proforma", "tax", "receipt", "credit_note", "voucher"]


class LineIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Annotated[str, Field(min_length=1, max_length=20)]
    amount_paise: Annotated[int, Field(ge=0)]
    currency: Annotated[str, Field(min_length=3, max_length=3)]
    source_type: Annotated[str, Field(min_length=1, max_length=40)]
    source_id: UUID | None = None


class InvoiceIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    booking_id: UUID
    kind: Kind
    lines: Annotated[tuple[LineIn, ...], Field(min_length=1)]
    series: Annotated[str, Field(min_length=1, max_length=40)]
    financial_year: Annotated[str, Field(min_length=7, max_length=7)]


class VoidIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason_code: Annotated[str, Field(min_length=1, max_length=80)]


class InvoiceOut(BaseModel):
    id: UUID
    booking_id: UUID
    series: str
    financial_year: str
    number: int
    kind: str
    status: str
    total_paise: int
    currency: str
    lines: list[dict[str, object]]
    pdf_ref: str | None
    issued_at: datetime | None
    accountant_id: UUID | None
    void_reason: str | None

    @classmethod
    def from_model(cls, row: object) -> InvoiceOut:
        return cls.model_validate(row, from_attributes=True)


def _service(db: Session, auth: AuthContext, audit: AuditWriter | None = None) -> BillingService:
    return BillingService(db, tenant_id=auth.user.tenant_id, audit=audit)


def _error(exc: BillingError) -> HTTPException:
    code = "billing_needs_config" if "NEEDS_CONFIG" in str(exc) else "billing_conflict"
    http = status.HTTP_409_CONFLICT
    if "not_found" in str(exc):
        code, http = "billing_not_found", status.HTTP_404_NOT_FOUND
    return HTTPException(status_code=http, detail=code)


@router.post("/invoices", response_model=InvoiceOut)
def create_invoice(
    payload: InvoiceIn,
    auth: Annotated[AuthContext, Depends(require(Permission.BILLING_WRITE))],
    db: Annotated[Session, Depends(get_db)],
    audit: Annotated[AuditWriter, Depends(get_audit_writer)],
) -> InvoiceOut:
    try:
        row = _service(db, auth, audit).create_invoice(
            booking_id=payload.booking_id,
            kind=payload.kind,
            lines=tuple(
                LedgerLine(
                    kind=line.kind,
                    amount_paise=line.amount_paise,
                    currency=line.currency,
                    source_type=line.source_type,
                    source_id=line.source_id,
                )
                for line in payload.lines
            ),
            series=payload.series,
            financial_year=payload.financial_year,
            requested_by=auth.user.id,
        )
    except BillingError as exc:
        raise _error(exc) from exc
    db.commit()
    return InvoiceOut.from_model(row)


@router.get("/invoices/{invoice_id}", response_model=InvoiceOut)
def get_invoice(
    invoice_id: UUID,
    auth: Annotated[AuthContext, Depends(require(Permission.BILLING_READ))],
    db: Annotated[Session, Depends(get_db)],
) -> InvoiceOut:
    try:
        return InvoiceOut.from_model(_service(db, auth).invoice(invoice_id))
    except BillingError as exc:
        raise _error(exc) from exc


@router.get("/invoices", response_model=list[InvoiceOut])
def list_invoices(
    auth: Annotated[AuthContext, Depends(require(Permission.BILLING_READ))],
    db: Annotated[Session, Depends(get_db)],
    booking_id: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[InvoiceOut]:
    from sqlalchemy import select

    from travelos.billing.models import Invoice

    statement = select(Invoice).where(Invoice.tenant_id == auth.user.tenant_id)
    if booking_id is not None:
        statement = statement.where(Invoice.booking_id == booking_id)
    rows = list(db.execute(statement.limit(limit)).scalars())
    return [InvoiceOut.from_model(row) for row in rows]


@router.post("/invoices/{invoice_id}/submit", response_model=InvoiceOut)
def submit_invoice(
    invoice_id: UUID,
    auth: Annotated[AuthContext, Depends(require(Permission.BILLING_WRITE))],
    db: Annotated[Session, Depends(get_db)],
    audit: Annotated[AuditWriter, Depends(get_audit_writer)],
) -> InvoiceOut:
    try:
        row = _service(db, auth, audit).submit_invoice(invoice_id, requested_by=auth.user.id)
    except BillingError as exc:
        raise _error(exc) from exc
    db.commit()
    return InvoiceOut.from_model(row)


@router.post("/invoices/{invoice_id}/issue", response_model=InvoiceOut)
def issue_invoice(
    invoice_id: UUID,
    auth: Annotated[AuthContext, Depends(require(Permission.BILLING_WRITE))],
    db: Annotated[Session, Depends(get_db)],
    audit: Annotated[AuditWriter, Depends(get_audit_writer)],
) -> InvoiceOut:
    """Accountant approval is the signed-in user id; no client flag is trusted."""

    try:
        row = _service(db, auth, audit).issue_invoice(invoice_id, accountant_id=auth.user.id)
    except BillingError as exc:
        raise _error(exc) from exc
    db.commit()
    return InvoiceOut.from_model(row)


@router.post("/invoices/{invoice_id}/void", response_model=InvoiceOut)
def void_invoice(
    invoice_id: UUID,
    payload: VoidIn,
    auth: Annotated[AuthContext, Depends(require(Permission.BILLING_WRITE))],
    db: Annotated[Session, Depends(get_db)],
    audit: Annotated[AuditWriter, Depends(get_audit_writer)],
) -> InvoiceOut:
    try:
        row = _service(db, auth, audit).void_invoice(
            invoice_id, reason_code=payload.reason_code, actor_id=auth.user.id
        )
    except BillingError as exc:
        raise _error(exc) from exc
    db.commit()
    return InvoiceOut.from_model(row)


@router.post("/invoices/{invoice_id}/render")
def render_invoice(
    invoice_id: UUID,
    auth: Annotated[AuthContext, Depends(require(Permission.BILLING_READ))],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    try:
        pdf = _service(db, auth).render_invoice(invoice_id)
    except BillingError as exc:
        raise _error(exc) from exc
    return Response(content=pdf, media_type="application/pdf")


__all__ = ["router"]
