"""Shadow-run API: intake copy, staff feedback, weekly reports and sign-off."""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from travelos.api.deps import (
    AuthContext,
    client_ip,
    get_app_settings,
    get_db,
    require,
)
from travelos.core.audit import Actor
from travelos.core.config import Settings
from travelos.security.permissions import Permission
from travelos.shadow.errors import (
    ShadowChecklistIncompleteError,
    ShadowConflictError,
    ShadowError,
    ShadowModeError,
    ShadowNotFoundError,
    ShadowPermissionError,
    ShadowValidationError,
)
from travelos.shadow.models import ShadowFeedback, ShadowGoNoGo, ShadowIntake, ShadowWeeklyReport
from travelos.shadow.service import ShadowRunService

router = APIRouter(prefix="/shadow", tags=["shadow"])

_ERROR_STATUS: dict[type[ShadowError], tuple[int, str]] = {
    ShadowNotFoundError: (status.HTTP_404_NOT_FOUND, "shadow_not_found"),
    ShadowValidationError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "shadow_validation_failed"),
    ShadowModeError: (status.HTTP_409_CONFLICT, "shadow_mode_required"),
    ShadowChecklistIncompleteError: (
        status.HTTP_409_CONFLICT,
        "shadow_checklist_incomplete",
    ),
    ShadowConflictError: (status.HTTP_409_CONFLICT, "shadow_conflict"),
    ShadowPermissionError: (status.HTTP_403_FORBIDDEN, "shadow_permission_denied"),
}


def _http_error(exc: ShadowError) -> HTTPException:
    for kind, (code, detail) in _ERROR_STATUS.items():
        if isinstance(exc, kind):
            return HTTPException(status_code=code, detail=detail)
    return HTTPException(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        detail="shadow_error",
    )


class IntakeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    channel: str
    external_id: str
    body: str
    occurred_at: datetime
    intake_method: str = "forwarded"
    external_thread_id: str | None = None
    media_refs: list[str] = Field(default_factory=list)


class ShadowIntakeOut(BaseModel):
    id: UUID
    channel: str
    external_id: str
    intake_method: str
    occurred_at: datetime
    received_by: UUID | None
    message_id: UUID
    inquiry_id: UUID
    created_at: datetime


class ShadowIntakeCreateOut(ShadowIntakeOut):
    duplicate: bool


class FeedbackIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    accuracy: str
    actual_action: str
    changed_what: str | None = None
    change_reason: str | None = None
    near_miss: bool = False
    near_miss_detail: str | None = None
    staff_minutes: int
    system_seconds: int | None = None
    staff_total_paise: int | None = None
    system_total_paise: int | None = None
    currency: str | None = None


class ShadowFeedbackOut(BaseModel):
    id: UUID
    intake_id: UUID
    accuracy: str
    actual_action: str
    changed_what: str | None
    change_reason: str | None
    near_miss: bool
    near_miss_detail: str | None
    staff_minutes: int
    system_seconds: int | None
    staff_total_paise: int | None
    system_total_paise: int | None
    currency: str | None
    staff_user_id: UUID | None
    recorded_at: datetime


class WeeklyReportIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    week_start: date


class ShadowWeeklyReportOut(BaseModel):
    id: UUID
    period_start: date
    period_end: date
    content: str
    summary: dict[str, Any]
    generated_by: UUID | None
    generated_at: datetime


class ShadowWeeklyReportGenerateOut(BaseModel):
    report: ShadowWeeklyReportOut
    regenerated: bool


class GoNoGoIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: str
    notes: str | None = None


class ShadowGoNoGoOut(BaseModel):
    id: UUID
    decision: str
    checklist: dict[str, Any]
    notes: str | None
    signed_by: UUID
    signed_at: datetime


class ShadowGoNoGoStateOut(BaseModel):
    checklist: dict[str, Any]
    history: list[ShadowGoNoGoOut]


def _intake_out(row: ShadowIntake) -> ShadowIntakeOut:
    return ShadowIntakeOut(
        id=row.id,
        channel=row.channel,
        external_id=row.external_id,
        intake_method=row.intake_method,
        occurred_at=row.occurred_at,
        received_by=row.received_by,
        message_id=row.message_id,
        inquiry_id=row.inquiry_id,
        created_at=row.created_at,
    )


def _feedback_out(row: ShadowFeedback) -> ShadowFeedbackOut:
    return ShadowFeedbackOut(
        id=row.id,
        intake_id=row.intake_id,
        accuracy=row.accuracy,
        actual_action=row.actual_action,
        changed_what=row.changed_what,
        change_reason=row.change_reason,
        near_miss=row.near_miss,
        near_miss_detail=row.near_miss_detail,
        staff_minutes=row.staff_minutes,
        system_seconds=row.system_seconds,
        staff_total_paise=row.staff_total_paise,
        system_total_paise=row.system_total_paise,
        currency=row.currency,
        staff_user_id=row.staff_user_id,
        recorded_at=row.recorded_at,
    )


def _report_out(row: ShadowWeeklyReport) -> ShadowWeeklyReportOut:
    return ShadowWeeklyReportOut(
        id=row.id,
        period_start=row.period_start,
        period_end=row.period_end,
        content=row.content,
        summary=row.summary,
        generated_by=row.generated_by,
        generated_at=row.generated_at,
    )


def _go_no_go_out(row: ShadowGoNoGo) -> ShadowGoNoGoOut:
    return ShadowGoNoGoOut(
        id=row.id,
        decision=row.decision,
        checklist=row.checklist,
        notes=row.notes,
        signed_by=row.signed_by,
        signed_at=row.signed_at,
    )


@router.post("/intakes", response_model=ShadowIntakeCreateOut)
def create_intake(
    payload: IntakeIn,
    request: Request,
    auth: Annotated[AuthContext, Depends(require(Permission.SHADOW_WRITE))],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> ShadowIntakeCreateOut:
    try:
        result = ShadowRunService(mode=settings.mode).record_intake(
            db,
            channel=payload.channel,
            external_id=payload.external_id,
            body=payload.body,
            occurred_at=payload.occurred_at,
            intake_method=payload.intake_method,
            external_thread_id=payload.external_thread_id,
            media_refs=payload.media_refs,
            received_by=auth.user.id,
            tenant_id=auth.user.tenant_id,
            actor=Actor.user(auth.user.id),
            ip=client_ip(request),
        )
        db.commit()
    except ShadowError as exc:
        db.rollback()
        raise _http_error(exc) from exc
    base = _intake_out(result.intake)
    return ShadowIntakeCreateOut(**base.model_dump(), duplicate=result.duplicate)


@router.get("/intakes", response_model=list[ShadowIntakeOut])
def list_intakes(
    auth: Annotated[AuthContext, Depends(require(Permission.SHADOW_READ))],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> list[ShadowIntakeOut]:
    try:
        rows = ShadowRunService(mode=settings.mode).list_intakes(db, tenant_id=auth.user.tenant_id)
    except ShadowError as exc:
        raise _http_error(exc) from exc
    return [_intake_out(row) for row in rows]


@router.post("/intakes/{intake_id}/feedback", response_model=ShadowFeedbackOut)
def record_feedback(
    intake_id: UUID,
    payload: FeedbackIn,
    request: Request,
    auth: Annotated[AuthContext, Depends(require(Permission.SHADOW_WRITE))],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> ShadowFeedbackOut:
    try:
        result = ShadowRunService(mode=settings.mode).record_feedback(
            db,
            intake_id=intake_id,
            accuracy=payload.accuracy,
            actual_action=payload.actual_action,
            changed_what=payload.changed_what,
            change_reason=payload.change_reason,
            near_miss=payload.near_miss,
            near_miss_detail=payload.near_miss_detail,
            staff_minutes=payload.staff_minutes,
            system_seconds=payload.system_seconds,
            staff_total_paise=payload.staff_total_paise,
            system_total_paise=payload.system_total_paise,
            currency=payload.currency,
            staff_user_id=auth.user.id,
            tenant_id=auth.user.tenant_id,
            actor=Actor.user(auth.user.id),
            ip=client_ip(request),
        )
        db.commit()
    except ShadowError as exc:
        db.rollback()
        raise _http_error(exc) from exc
    return _feedback_out(result.feedback)


@router.get("/feedback", response_model=list[ShadowFeedbackOut])
def list_feedback(
    auth: Annotated[AuthContext, Depends(require(Permission.SHADOW_READ))],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> list[ShadowFeedbackOut]:
    try:
        rows = ShadowRunService(mode=settings.mode).list_feedback(db, tenant_id=auth.user.tenant_id)
    except ShadowError as exc:
        raise _http_error(exc) from exc
    return [_feedback_out(row) for row in rows]


@router.post("/reports", response_model=ShadowWeeklyReportGenerateOut)
def generate_weekly_report(
    payload: WeeklyReportIn,
    request: Request,
    auth: Annotated[AuthContext, Depends(require(Permission.SHADOW_WRITE))],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> ShadowWeeklyReportGenerateOut:
    try:
        result = ShadowRunService(mode=settings.mode).generate_weekly_report(
            db,
            week_start=payload.week_start,
            generated_by=auth.user.id,
            tenant_id=auth.user.tenant_id,
            actor=Actor.user(auth.user.id),
            ip=client_ip(request),
        )
        db.commit()
    except ShadowError as exc:
        db.rollback()
        raise _http_error(exc) from exc
    return ShadowWeeklyReportGenerateOut(
        report=_report_out(result.report),
        regenerated=result.regenerated,
    )


@router.get("/reports", response_model=list[ShadowWeeklyReportOut])
def list_weekly_reports(
    auth: Annotated[AuthContext, Depends(require(Permission.SHADOW_READ))],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> list[ShadowWeeklyReportOut]:
    try:
        rows = ShadowRunService(mode=settings.mode).list_weekly_reports(
            db, tenant_id=auth.user.tenant_id
        )
    except ShadowError as exc:
        raise _http_error(exc) from exc
    return [_report_out(row) for row in rows]


@router.get("/reports/{report_id}", response_model=ShadowWeeklyReportOut)
def get_weekly_report(
    report_id: UUID,
    auth: Annotated[AuthContext, Depends(require(Permission.SHADOW_READ))],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> ShadowWeeklyReportOut:
    try:
        row = ShadowRunService(mode=settings.mode).get_weekly_report(
            db, report_id=report_id, tenant_id=auth.user.tenant_id
        )
    except ShadowError as exc:
        raise _http_error(exc) from exc
    return _report_out(row)


@router.get("/go-no-go", response_model=ShadowGoNoGoStateOut)
def get_go_no_go(
    auth: Annotated[AuthContext, Depends(require(Permission.SHADOW_READ))],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> ShadowGoNoGoStateOut:
    service = ShadowRunService(mode=settings.mode)
    try:
        checklist = service.checklist(db, tenant_id=auth.user.tenant_id)
        history = service.list_go_no_go(db, tenant_id=auth.user.tenant_id)
    except ShadowError as exc:
        raise _http_error(exc) from exc
    return ShadowGoNoGoStateOut(
        checklist=checklist.to_dict(),
        history=[_go_no_go_out(row) for row in history],
    )


@router.post("/go-no-go", response_model=ShadowGoNoGoOut)
def sign_go_no_go(
    payload: GoNoGoIn,
    request: Request,
    auth: Annotated[AuthContext, Depends(require(Permission.SHADOW_SIGNOFF))],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> ShadowGoNoGoOut:
    try:
        row = ShadowRunService(mode=settings.mode).sign_go_no_go(
            db,
            decision=payload.decision,
            signed_by=auth.user.id,
            actor_role=auth.user.role,
            notes=payload.notes,
            tenant_id=auth.user.tenant_id,
            actor=Actor.user(auth.user.id),
            ip=client_ip(request),
        )
        db.commit()
    except ShadowError as exc:
        db.rollback()
        raise _http_error(exc) from exc
    return _go_no_go_out(row)


__all__ = ["router"]
