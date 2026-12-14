"""Document bundles and customer portal links (task 022a). No sending here."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from travelos.api.deps import AuthContext, get_approval_service, get_audit_writer, get_db, require
from travelos.approval.service import ApprovalService
from travelos.core.audit import AuditWriter
from travelos.documents.service import (
    DocumentError,
    DocumentMismatchError,
    DocumentNotFoundError,
    DocumentService,
    PortalLinkError,
)
from travelos.security.permissions import Permission

router = APIRouter(prefix="/documents", tags=["documents"])
public_router = APIRouter(prefix="/public/documents", tags=["documents"])


class DocumentIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Annotated[str, Field(min_length=1, max_length=20)]
    reference: Annotated[str, Field(min_length=1, max_length=200)]
    data: dict[str, object]


class BundleIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    booking_id: UUID
    documents: Annotated[tuple[DocumentIn, ...], Field(min_length=1)]


class LinkIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ttl_minutes: Annotated[int, Field(ge=1, le=43_200)] = 720


class BundleOut(BaseModel):
    id: UUID
    booking_id: UUID
    status: str
    checked_at: datetime | None

    @classmethod
    def from_model(cls, row: object) -> BundleOut:
        return cls.model_validate(row, from_attributes=True)


class CheckOut(BaseModel):
    passed: bool
    codes: list[str]


class LinkOut(BaseModel):
    token: str
    link_id: UUID
    expires_at: datetime


class DeliveryIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    channel: Annotated[str, Field(min_length=2, max_length=20)]


class DeliveryOut(BaseModel):
    id: UUID
    bundle_id: UUID
    channel: str
    approval_id: UUID | None
    status: str

    @classmethod
    def from_model(cls, row: object) -> DeliveryOut:
        return cls.model_validate(row, from_attributes=True)


def _service(db: Session, auth: AuthContext, audit: AuditWriter | None = None) -> DocumentService:
    return DocumentService(db, tenant_id=auth.user.tenant_id, audit=audit)


def _error(exc: DocumentError) -> HTTPException:
    if isinstance(exc, DocumentNotFoundError):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="document_not_found")
    if isinstance(exc, DocumentMismatchError):
        return HTTPException(status_code=status.HTTP_409_CONFLICT, detail="document_mismatch")
    return HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="invalid_document"
    )


@router.post("/bundles", response_model=BundleOut)
def create_bundle(
    payload: BundleIn,
    auth: Annotated[AuthContext, Depends(require(Permission.CRM_WRITE))],
    db: Annotated[Session, Depends(get_db)],
    audit: Annotated[AuditWriter, Depends(get_audit_writer)],
) -> BundleOut:
    try:
        row = _service(db, auth, audit).create_bundle(
            booking_id=payload.booking_id,
            documents=tuple((item.kind, item.reference, item.data) for item in payload.documents),
            created_by=auth.user.id,
        )
    except DocumentError as exc:
        raise _error(exc) from exc
    db.commit()
    return BundleOut.from_model(row)


@router.get("/bundles/{bundle_id}", response_model=BundleOut)
def get_bundle(
    bundle_id: UUID,
    auth: Annotated[AuthContext, Depends(require(Permission.CRM_READ))],
    db: Annotated[Session, Depends(get_db)],
) -> BundleOut:
    try:
        return BundleOut.from_model(_service(db, auth).bundle(bundle_id))
    except DocumentError as exc:
        raise _error(exc) from exc


@router.post("/bundles/{bundle_id}/check", response_model=CheckOut)
def check_bundle(
    bundle_id: UUID,
    auth: Annotated[AuthContext, Depends(require(Permission.CRM_WRITE))],
    db: Annotated[Session, Depends(get_db)],
    audit: Annotated[AuditWriter, Depends(get_audit_writer)],
) -> CheckOut:
    try:
        report = _service(db, auth, audit).check(bundle_id)
    except DocumentError as exc:
        raise _error(exc) from exc
    db.commit()
    return CheckOut(passed=report.passed, codes=list(report.codes))


@router.post("/bundles/{bundle_id}/links", response_model=LinkOut)
def issue_link(
    bundle_id: UUID,
    payload: LinkIn,
    auth: Annotated[AuthContext, Depends(require(Permission.CRM_WRITE))],
    db: Annotated[Session, Depends(get_db)],
    audit: Annotated[AuditWriter, Depends(get_audit_writer)],
) -> LinkOut:
    try:
        issued = _service(db, auth, audit).issue_link(
            bundle_id, created_by=auth.user.id, ttl_minutes=payload.ttl_minutes
        )
    except DocumentError as exc:
        raise _error(exc) from exc
    db.commit()
    return LinkOut(token=issued.token, link_id=issued.link_id, expires_at=issued.expires_at)


@router.post("/links/{link_id}/revoke", response_model=BundleOut)
def revoke_link(
    link_id: UUID,
    auth: Annotated[AuthContext, Depends(require(Permission.CRM_WRITE))],
    db: Annotated[Session, Depends(get_db)],
    audit: Annotated[AuditWriter, Depends(get_audit_writer)],
) -> BundleOut:
    try:
        link = _service(db, auth, audit).revoke_link(link_id, actor_id=auth.user.id)
    except DocumentError as exc:
        raise _error(exc) from exc
    db.commit()
    row = _service(db, auth).bundle(link.bundle_id)
    return BundleOut.from_model(row)


@router.post("/bundles/{bundle_id}/render")
def render_bundle(
    bundle_id: UUID,
    auth: Annotated[AuthContext, Depends(require(Permission.CRM_READ))],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    try:
        pdf = _service(db, auth).render_bundle(bundle_id)
    except DocumentError as exc:
        raise _error(exc) from exc
    return Response(content=pdf, media_type="application/pdf")


@router.post("/bundles/{bundle_id}/delivery", response_model=DeliveryOut)
def request_delivery(
    bundle_id: UUID,
    payload: DeliveryIn,
    auth: Annotated[AuthContext, Depends(require(Permission.CRM_WRITE))],
    db: Annotated[Session, Depends(get_db)],
    audit: Annotated[AuditWriter, Depends(get_audit_writer)],
    approvals: Annotated[ApprovalService, Depends(get_approval_service)],
) -> DeliveryOut:
    service = DocumentService(db, tenant_id=auth.user.tenant_id, audit=audit, approvals=approvals)
    try:
        row = service.request_delivery(
            bundle_id, channel=payload.channel, requested_by=auth.user.id
        )
    except DocumentError as exc:
        raise _error(exc) from exc
    db.commit()
    return DeliveryOut.from_model(row)


@public_router.get("/{token}")
def read_portal(
    token: str,
    db: Annotated[Session, Depends(get_db)],
    audit: Annotated[AuditWriter, Depends(get_audit_writer)],
) -> dict[str, object]:
    from travelos.core.db import DEFAULT_TENANT_ID

    try:
        view = DocumentService(db, tenant_id=DEFAULT_TENANT_ID, audit=audit).read_portal(token)
    except PortalLinkError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="portal_link_unavailable"
        ) from exc
    db.commit()
    return view.to_dict()


__all__ = ["public_router", "router"]
