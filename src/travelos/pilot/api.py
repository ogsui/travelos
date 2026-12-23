"""Pilot readiness, staged channel and monitoring API (task 040)."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from travelos.api.deps import AuthContext, get_app_settings, get_db, require
from travelos.core.config import Settings
from travelos.pilot.errors import (
    PilotConflictError,
    PilotError,
    PilotPermissionError,
    PilotReadinessError,
    PilotValidationError,
)
from travelos.pilot.service import PilotService
from travelos.security.permissions import Permission

router = APIRouter(prefix="/pilot", tags=["pilot"])

_ERROR_STATUS: dict[type[PilotError], tuple[int, str]] = {
    PilotValidationError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "pilot_validation_failed"),
    PilotPermissionError: (status.HTTP_403_FORBIDDEN, "pilot_permission_denied"),
    PilotConflictError: (status.HTTP_409_CONFLICT, "pilot_conflict"),
    PilotReadinessError: (status.HTTP_409_CONFLICT, "pilot_not_ready"),
}


def _http_error(exc: PilotError) -> HTTPException:
    for kind, (code, detail) in _ERROR_STATUS.items():
        if isinstance(exc, kind):
            return HTTPException(status_code=code, detail=detail)
    return HTTPException(status_code=500, detail="pilot_error")


class ChecklistIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: dict[str, str]
    scope: dict[str, str]


class ChannelStageIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    channel: str
    stage_order: int
    status: str
    evidence_ref: str


def _service(
    db: Session,
    settings: Settings,
    auth: AuthContext,
) -> PilotService:
    return PilotService(
        db,
        settings=settings,
        tenant_id=auth.user.tenant_id,
    )


@router.get("/status")
def pilot_status(
    auth: Annotated[AuthContext, Depends(require(Permission.PILOT_READ))],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> dict[str, Any]:
    return _service(db, settings, auth).status()


@router.get("/monitoring")
def pilot_monitoring(
    auth: Annotated[AuthContext, Depends(require(Permission.PILOT_READ))],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> dict[str, Any]:
    return _service(db, settings, auth).monitoring()


@router.post("/checklist")
def sign_checklist(
    payload: ChecklistIn,
    auth: Annotated[AuthContext, Depends(require(Permission.PILOT_WRITE))],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> dict[str, Any]:
    service = _service(db, settings, auth)
    try:
        row, report = service.sign_checklist(
            payload.items,
            payload.scope,
            actor_id=auth.user.id,
            actor_role=auth.user.role,
        )
        db.commit()
    except PilotError as exc:
        db.rollback()
        raise _http_error(exc) from exc
    return {
        "checklist": {
            "id": str(row.id),
            "digest": row.digest,
            "signed_by": str(row.signed_by),
            "signed_at": row.signed_at.isoformat(),
            "item_count": len(row.items),
            "scope": row.scope,
        },
        "readiness": report.to_dict(),
    }


@router.post("/channels")
def record_channel_stage(
    payload: ChannelStageIn,
    auth: Annotated[AuthContext, Depends(require(Permission.PILOT_WRITE))],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> dict[str, Any]:
    service = _service(db, settings, auth)
    try:
        row = service.record_channel_stage(
            payload.channel,
            payload.stage_order,
            payload.status,
            payload.evidence_ref,
            actor_id=auth.user.id,
            actor_role=auth.user.role,
        )
        db.commit()
    except PilotError as exc:
        db.rollback()
        raise _http_error(exc) from exc
    return {
        "id": str(row.id),
        "channel": row.channel,
        "stage_order": row.stage_order,
        "status": row.status,
        "evidence_ref": row.evidence_ref,
        "decided_by": str(row.decided_by),
        "decided_at": row.decided_at.isoformat(),
    }
