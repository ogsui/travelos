"""Privacy workflow API: approval-gated customer export and erasure."""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from travelos.api.deps import (
    AuthContext,
    client_ip,
    get_approval_service,
    get_db,
    require,
)
from travelos.approval.errors import (
    ApprovalError,
    ApprovalNotFoundError,
    PolicyDeniedError,
)
from travelos.approval.service import ApprovalService
from travelos.core.audit import Actor
from travelos.privacy.erasure_service import PrivacyErasureService
from travelos.privacy.errors import (
    PrivacyConfigError,
    PrivacyConflictError,
    PrivacyError,
    PrivacyNotFoundError,
    PrivacyPermissionError,
    PrivacyValidationError,
)
from travelos.privacy.export_service import PrivacyExportService
from travelos.security.permissions import Permission

router = APIRouter(prefix="/privacy", tags=["privacy"])

_ERROR_STATUS: dict[type[PrivacyError], tuple[int, str]] = {
    PrivacyNotFoundError: (status.HTTP_404_NOT_FOUND, "privacy_not_found"),
    PrivacyValidationError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "privacy_validation_failed"),
    PrivacyConflictError: (status.HTTP_409_CONFLICT, "privacy_conflict"),
    PrivacyConfigError: (status.HTTP_503_SERVICE_UNAVAILABLE, "needs_config"),
    PrivacyPermissionError: (status.HTTP_403_FORBIDDEN, "privacy_permission_denied"),
}


def _http_error(exc: PrivacyError) -> HTTPException:
    for kind, (code, detail) in _ERROR_STATUS.items():
        if isinstance(exc, kind):
            return HTTPException(status_code=code, detail=detail)
    return HTTPException(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        detail="privacy_error",
    )


def _approval_http_error(exc: ApprovalError) -> HTTPException:
    if isinstance(exc, ApprovalNotFoundError):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="approval_not_found")
    if isinstance(exc, PolicyDeniedError):
        return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="autonomy_denied")
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail="approval_error")


class PrivacyReasonIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: Annotated[str | None, Field(default=None, max_length=500)]


class PrivacyRequestOut(BaseModel):
    approval_id: UUID
    customer_id: UUID
    snapshot_digest: str
    counts: dict[str, int]
    status: str


class PrivacyExportOut(BaseModel):
    approval_id: UUID
    customer_id: UUID
    snapshot_digest: str
    counts: dict[str, int]
    data: dict[str, Any]


class PrivacyErasureOut(BaseModel):
    approval_id: UUID
    customer_id: UUID
    snapshot_digest: str
    counts: dict[str, int]
    already_applied: bool


@router.post("/customers/{customer_id}/export", response_model=PrivacyRequestOut)
def request_customer_export(
    customer_id: UUID,
    payload: PrivacyReasonIn,
    request: Request,
    auth: Annotated[AuthContext, Depends(require(Permission.PRIVACY_EXPORT))],
    db: Annotated[Session, Depends(get_db)],
    approvals: Annotated[ApprovalService, Depends(get_approval_service)],
) -> PrivacyRequestOut:
    try:
        result = PrivacyExportService().request_export(
            db,
            customer_id=customer_id,
            requested_by=auth.user.id,
            reason=payload.reason,
            tenant_id=auth.user.tenant_id,
            ip=client_ip(request),
            approvals=approvals,
        )
        db.commit()
    except PrivacyError as exc:
        db.rollback()
        raise _http_error(exc) from exc
    except ApprovalError as exc:
        db.rollback()
        raise _approval_http_error(exc) from exc
    approval = result.approval
    db.refresh(approval)
    return PrivacyRequestOut(
        approval_id=approval.id,
        customer_id=result.customer_id,
        snapshot_digest=result.snapshot_digest,
        counts=result.counts,
        status=approval.status,
    )


@router.post("/exports/apply/{approval_id}", response_model=PrivacyExportOut)
def apply_customer_export(
    approval_id: UUID,
    request: Request,
    auth: Annotated[AuthContext, Depends(require(Permission.PRIVACY_EXPORT))],
    db: Annotated[Session, Depends(get_db)],
) -> PrivacyExportOut:
    try:
        result = PrivacyExportService().apply_export(
            db,
            approval_id=approval_id,
            actor=Actor.user(auth.user.id),
            tenant_id=auth.user.tenant_id,
            ip=client_ip(request),
        )
        db.commit()
    except PrivacyError as exc:
        db.rollback()
        raise _http_error(exc) from exc
    return PrivacyExportOut(
        approval_id=result.approval_id,
        customer_id=result.customer_id,
        snapshot_digest=result.snapshot_digest,
        counts=result.counts,
        data=result.data,
    )


@router.post("/customers/{customer_id}/erase", response_model=PrivacyRequestOut)
def request_customer_erasure(
    customer_id: UUID,
    payload: PrivacyReasonIn,
    request: Request,
    auth: Annotated[AuthContext, Depends(require(Permission.PRIVACY_ERASE))],
    db: Annotated[Session, Depends(get_db)],
    approvals: Annotated[ApprovalService, Depends(get_approval_service)],
) -> PrivacyRequestOut:
    try:
        result = PrivacyErasureService().request_erasure(
            db,
            customer_id=customer_id,
            requested_by=auth.user.id,
            reason=payload.reason,
            tenant_id=auth.user.tenant_id,
            ip=client_ip(request),
            approvals=approvals,
        )
        db.commit()
    except PrivacyError as exc:
        db.rollback()
        raise _http_error(exc) from exc
    except ApprovalError as exc:
        db.rollback()
        raise _approval_http_error(exc) from exc
    approval = result.approval
    db.refresh(approval)
    return PrivacyRequestOut(
        approval_id=approval.id,
        customer_id=result.customer_id,
        snapshot_digest=result.snapshot_digest,
        counts=result.counts,
        status=approval.status,
    )


@router.post("/erasures/apply/{approval_id}", response_model=PrivacyErasureOut)
def apply_customer_erasure(
    approval_id: UUID,
    request: Request,
    auth: Annotated[AuthContext, Depends(require(Permission.PRIVACY_ERASE))],
    db: Annotated[Session, Depends(get_db)],
) -> PrivacyErasureOut:
    try:
        result = PrivacyErasureService().apply_erasure(
            db,
            approval_id=approval_id,
            actor=Actor.user(auth.user.id),
            actor_role=auth.user.role,
            tenant_id=auth.user.tenant_id,
            ip=client_ip(request),
        )
        db.commit()
    except PrivacyError as exc:
        db.rollback()
        raise _http_error(exc) from exc
    return PrivacyErasureOut(
        approval_id=result.approval_id,
        customer_id=result.customer_id,
        snapshot_digest=result.snapshot_digest,
        counts=result.counts,
        already_applied=result.already_applied,
    )


__all__ = ["router"]
