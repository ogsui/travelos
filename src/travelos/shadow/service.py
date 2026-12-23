"""Service for the 30-day shadow run.

Every operation refuses to run unless ``MODE=shadow``. Intake copies a real
inquiry into the existing encrypted message/inquiry tables without sending
anything; feedback stores what staff actually did; weekly reports and the
go/no-go checklist are deterministic; sign-off is owner-only and append-only.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from travelos.channels.service import ChannelService, InboundMessage
from travelos.core.audit import Actor, AuditWriter
from travelos.core.clock import Clock, SystemClock
from travelos.core.config import Mode
from travelos.core.db import DEFAULT_TENANT_ID
from travelos.core.models import AuditLog
from travelos.inquiry.service import InquiryService
from travelos.shadow.errors import (
    ShadowChecklistIncompleteError,
    ShadowConflictError,
    ShadowModeError,
    ShadowNotFoundError,
    ShadowPermissionError,
    ShadowValidationError,
)
from travelos.shadow.models import (
    ShadowFeedback,
    ShadowGoNoGo,
    ShadowIntake,
    ShadowWeeklyReport,
)
from travelos.shadow.report import (
    ACCURACY_VALUES,
    OUTBOUND_ACTIONS,
    AuditEventSnapshot,
    Checklist,
    FeedbackSnapshot,
    IntakeSnapshot,
    ReportSnapshot,
    WeeklyReport,
    build_checklist,
    build_weekly_report,
)

_CHANNELS = frozenset(
    {"whatsapp", "email", "sms", "phone", "instagram", "facebook", "google_business", "web_form"}
)
_INTAKE_METHODS = frozenset({"forwarded", "mirror"})
_DECISIONS = frozenset({"go", "no_go"})
_CURRENCY = re.compile(r"^[A-Z]{3}$")
_MAX_BODY = 100_000
_MAX_ID = 255
_MAX_ACTUAL_ACTION = 4_000
_MAX_FEEDBACK_TEXT = 2_000
_MAX_NOTES = 4_000


@dataclass(frozen=True, slots=True)
class IntakeResult:
    intake: ShadowIntake
    duplicate: bool


@dataclass(frozen=True, slots=True)
class FeedbackResult:
    feedback: ShadowFeedback
    created: bool


@dataclass(frozen=True, slots=True)
class WeeklyReportResult:
    report: ShadowWeeklyReport
    regenerated: bool


def _clean_text(value: object, label: str, *, max_length: int, required: bool) -> str | None:
    if value is None:
        if required:
            raise ShadowValidationError(f"{label} is required")
        return None
    if not isinstance(value, str):
        raise ShadowValidationError(f"{label} must be text")
    cleaned = value.strip()
    if not cleaned:
        if required:
            raise ShadowValidationError(f"{label} must not be blank")
        return None
    if len(cleaned) > max_length:
        raise ShadowValidationError(f"{label} exceeds {max_length} characters")
    return cleaned


def _non_negative_int(value: object, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ShadowValidationError(f"{label} must be an integer")
    if value < 0:
        raise ShadowValidationError(f"{label} must not be negative")
    return value


def _optional_non_negative_int(value: object, label: str) -> int | None:
    if value is None:
        return None
    return _non_negative_int(value, label)


def _aware_utc(value: object, label: str) -> datetime:
    if not isinstance(value, datetime):
        raise ShadowValidationError(f"{label} must be a datetime")
    if value.tzinfo is None or value.utcoffset() is None:
        raise ShadowValidationError(f"{label} must include a timezone")
    return value.astimezone(UTC)


class ShadowRunService:
    """Read-only intake, staff feedback, weekly review and owner sign-off."""

    def __init__(
        self,
        *,
        mode: Mode = Mode.TEST,
        clock: Clock | None = None,
        audit: AuditWriter | None = None,
        channels: ChannelService | None = None,
        inquiries: InquiryService | None = None,
    ) -> None:
        self._mode = mode
        self._clock = clock or SystemClock()
        self._audit = audit or AuditWriter()
        self._channels = channels or ChannelService(audit=self._audit)
        self._inquiries = inquiries or InquiryService(clock=self._clock, audit=self._audit)

    def _require_shadow(self) -> None:
        if self._mode is not Mode.SHADOW:
            raise ShadowModeError("shadow run requires MODE=shadow")

    @staticmethod
    def _actor(user_id: UUID | None) -> Actor:
        return Actor.user(user_id) if user_id is not None else Actor.system()

    # -- intake -----------------------------------------------------------

    def record_intake(
        self,
        db: Session,
        *,
        channel: object,
        external_id: object,
        body: object,
        occurred_at: object,
        intake_method: object = "forwarded",
        external_thread_id: object = None,
        media_refs: Sequence[str] = (),
        received_by: UUID | None = None,
        tenant_id: UUID = DEFAULT_TENANT_ID,
        actor: Actor | None = None,
        ip: str | None = None,
    ) -> IntakeResult:
        self._require_shadow()
        if not isinstance(channel, str) or channel not in _CHANNELS:
            raise ShadowValidationError("unsupported channel")
        if not isinstance(intake_method, str) or intake_method not in _INTAKE_METHODS:
            raise ShadowValidationError("intake_method must be forwarded or mirror")
        clean_external = _clean_text(external_id, "external_id", max_length=_MAX_ID, required=True)
        assert clean_external is not None
        clean_thread = (
            _clean_text(
                external_thread_id,
                "external_thread_id",
                max_length=_MAX_ID,
                required=True,
            )
            if external_thread_id is not None
            else clean_external
        )
        assert clean_thread is not None
        clean_body = _clean_text(body, "body", max_length=_MAX_BODY, required=True)
        assert clean_body is not None
        occurred = _aware_utc(occurred_at, "occurred_at")
        if isinstance(media_refs, str) or not isinstance(media_refs, Sequence):
            raise ShadowValidationError("media_refs must be a list of strings")
        if len(media_refs) > 20 or any(not isinstance(item, str) for item in media_refs):
            raise ShadowValidationError("media_refs must contain at most 20 strings")

        existing = db.execute(
            select(ShadowIntake).where(
                ShadowIntake.tenant_id == tenant_id,
                ShadowIntake.channel == channel,
                ShadowIntake.external_id == clean_external,
            )
        ).scalar_one_or_none()
        if existing is not None:
            self._audit.record(
                db,
                action="shadow.intake_duplicate",
                actor=actor or self._actor(received_by),
                subject_type="shadow_intake",
                subject_id=existing.id,
                after={
                    "channel": channel,
                    "intake_method": intake_method,
                    "duplicate": True,
                },
                ip=ip,
            )
            return IntakeResult(intake=existing, duplicate=True)

        inbound = self._channels.receive(
            db,
            event=InboundMessage(
                channel=channel,
                external_id=clean_external,
                external_thread_id=clean_thread,
                body=clean_body,
                occurred_at=occurred,
                media_refs=tuple(media_refs),
            ),
            tenant_id=tenant_id,
        )
        if inbound.duplicate:
            raise ShadowConflictError("inbound message already exists outside the shadow run")
        inquiry = self._inquiries.create(
            db,
            conversation_id=inbound.conversation.id,
            tenant_id=tenant_id,
            actor_id=received_by,
        )
        intake = ShadowIntake(
            tenant_id=tenant_id,
            channel=channel,
            external_id=clean_external,
            intake_method=intake_method,
            occurred_at=occurred,
            received_by=received_by,
            message_id=inbound.message.id,
            inquiry_id=inquiry.id,
        )
        db.add(intake)
        db.flush()
        self._audit.record(
            db,
            action="shadow.intake_received",
            actor=actor or self._actor(received_by),
            subject_type="shadow_intake",
            subject_id=intake.id,
            after={
                "channel": channel,
                "intake_method": intake_method,
                "message_id": inbound.message.id,
                "inquiry_id": inquiry.id,
                "duplicate": False,
            },
            ip=ip,
        )
        return IntakeResult(intake=intake, duplicate=False)

    def list_intakes(
        self,
        db: Session,
        *,
        tenant_id: UUID = DEFAULT_TENANT_ID,
        limit: int = 200,
    ) -> list[ShadowIntake]:
        self._require_shadow()
        bounded = max(1, min(limit, 500))
        return list(
            db.execute(
                select(ShadowIntake)
                .where(ShadowIntake.tenant_id == tenant_id)
                .order_by(ShadowIntake.occurred_at.desc(), ShadowIntake.id.desc())
                .limit(bounded)
            )
            .scalars()
            .all()
        )

    # -- staff feedback ---------------------------------------------------

    def record_feedback(
        self,
        db: Session,
        *,
        intake_id: UUID,
        accuracy: object,
        actual_action: object,
        changed_what: object = None,
        change_reason: object = None,
        near_miss: object = False,
        near_miss_detail: object = None,
        staff_minutes: object,
        system_seconds: object = None,
        staff_total_paise: object = None,
        system_total_paise: object = None,
        currency: object = None,
        staff_user_id: UUID | None = None,
        tenant_id: UUID = DEFAULT_TENANT_ID,
        actor: Actor | None = None,
        ip: str | None = None,
    ) -> FeedbackResult:
        self._require_shadow()
        intake = db.execute(
            select(ShadowIntake).where(
                ShadowIntake.id == intake_id, ShadowIntake.tenant_id == tenant_id
            )
        ).scalar_one_or_none()
        if intake is None:
            raise ShadowNotFoundError("shadow intake not found")

        if not isinstance(accuracy, str) or accuracy not in ACCURACY_VALUES:
            raise ShadowValidationError("accuracy is not a recognised value")
        clean_action = _clean_text(
            actual_action, "actual_action", max_length=_MAX_ACTUAL_ACTION, required=True
        )
        assert clean_action is not None
        clean_changed = _clean_text(
            changed_what, "changed_what", max_length=_MAX_FEEDBACK_TEXT, required=False
        )
        clean_reason = _clean_text(
            change_reason, "change_reason", max_length=_MAX_FEEDBACK_TEXT, required=False
        )
        if (clean_changed is None) != (clean_reason is None):
            raise ShadowValidationError("changed_what and change_reason must be supplied together")
        if not isinstance(near_miss, bool):
            raise ShadowValidationError("near_miss must be a boolean")
        clean_near_miss_detail = _clean_text(
            near_miss_detail,
            "near_miss_detail",
            max_length=_MAX_FEEDBACK_TEXT,
            required=False,
        )
        if near_miss and clean_near_miss_detail is None:
            raise ShadowValidationError("near_miss_detail is required when near_miss is true")
        if not near_miss and clean_near_miss_detail is not None:
            raise ShadowValidationError("near_miss_detail is only allowed when near_miss is true")

        minutes = _non_negative_int(staff_minutes, "staff_minutes")
        seconds = _optional_non_negative_int(system_seconds, "system_seconds")

        staff_total = _optional_non_negative_int(staff_total_paise, "staff_total_paise")
        system_total = _optional_non_negative_int(system_total_paise, "system_total_paise")
        clean_currency: str | None = None
        if currency is not None:
            if not isinstance(currency, str) or not _CURRENCY.fullmatch(currency):
                raise ShadowValidationError("currency must be a three-letter uppercase code")
            clean_currency = currency
        if (staff_total is None) != (system_total is None):
            raise ShadowValidationError(
                "staff_total_paise and system_total_paise must be supplied together"
            )
        if (staff_total is None) != (clean_currency is None):
            raise ShadowValidationError("currency must be supplied with both totals")

        now = _aware_utc(self._clock.now(), "clock")
        existing = db.execute(
            select(ShadowFeedback).where(
                ShadowFeedback.tenant_id == tenant_id,
                ShadowFeedback.intake_id == intake_id,
            )
        ).scalar_one_or_none()
        if existing is None:
            feedback = ShadowFeedback(
                tenant_id=tenant_id,
                intake_id=intake_id,
                accuracy=accuracy,
                actual_action=clean_action,
                changed_what=clean_changed,
                change_reason=clean_reason,
                near_miss=near_miss,
                near_miss_detail=clean_near_miss_detail,
                staff_minutes=minutes,
                system_seconds=seconds,
                staff_total_paise=staff_total,
                system_total_paise=system_total,
                currency=clean_currency,
                staff_user_id=staff_user_id,
                recorded_at=now,
            )
            db.add(feedback)
            db.flush()
            created = True
            action = "shadow.feedback_recorded"
        else:
            feedback = existing
            feedback.accuracy = accuracy
            feedback.actual_action = clean_action
            feedback.changed_what = clean_changed
            feedback.change_reason = clean_reason
            feedback.near_miss = near_miss
            feedback.near_miss_detail = clean_near_miss_detail
            feedback.staff_minutes = minutes
            feedback.system_seconds = seconds
            feedback.staff_total_paise = staff_total
            feedback.system_total_paise = system_total
            feedback.currency = clean_currency
            feedback.staff_user_id = staff_user_id
            feedback.recorded_at = now
            db.flush()
            created = False
            action = "shadow.feedback_updated"

        self._audit.record(
            db,
            action=action,
            actor=actor or self._actor(staff_user_id),
            subject_type="shadow_feedback",
            subject_id=feedback.id,
            after={
                "intake_id": intake_id,
                "accuracy": accuracy,
                "near_miss": near_miss,
                "staff_minutes": minutes,
                "system_seconds": seconds,
                "has_price_comparison": staff_total is not None,
                "has_changed_output": clean_changed is not None,
            },
            ip=ip,
        )
        return FeedbackResult(feedback=feedback, created=created)

    def list_feedback(
        self,
        db: Session,
        *,
        tenant_id: UUID = DEFAULT_TENANT_ID,
        limit: int = 200,
    ) -> list[ShadowFeedback]:
        self._require_shadow()
        bounded = max(1, min(limit, 500))
        return list(
            db.execute(
                select(ShadowFeedback)
                .where(ShadowFeedback.tenant_id == tenant_id)
                .order_by(ShadowFeedback.recorded_at.desc(), ShadowFeedback.id.desc())
                .limit(bounded)
            )
            .scalars()
            .all()
        )

    # -- weekly reports ---------------------------------------------------

    @staticmethod
    def _intake_snapshot(row: ShadowIntake) -> IntakeSnapshot:
        return IntakeSnapshot(
            id=row.id,
            channel=row.channel,
            occurred_at=row.occurred_at,
            received_by=row.received_by,
        )

    @staticmethod
    def _feedback_snapshot(row: ShadowFeedback) -> FeedbackSnapshot:
        return FeedbackSnapshot(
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
            recorded_at=row.recorded_at,
        )

    def _evaluate_checklist(self, db: Session, *, tenant_id: UUID, now: datetime) -> Checklist:
        intakes = list(
            db.execute(select(ShadowIntake).where(ShadowIntake.tenant_id == tenant_id))
            .scalars()
            .all()
        )
        feedback = list(
            db.execute(select(ShadowFeedback).where(ShadowFeedback.tenant_id == tenant_id))
            .scalars()
            .all()
        )
        reports = list(
            db.execute(select(ShadowWeeklyReport).where(ShadowWeeklyReport.tenant_id == tenant_id))
            .scalars()
            .all()
        )
        events_stmt = select(AuditLog.action, AuditLog.at).where(
            AuditLog.tenant_id == tenant_id,
            AuditLog.action.in_(sorted(OUTBOUND_ACTIONS)),
            AuditLog.at <= now,
        )
        earliest = min((intake.occurred_at for intake in intakes), default=None)
        if earliest is not None:
            events_stmt = events_stmt.where(AuditLog.at >= earliest)
        audit_events = [
            AuditEventSnapshot(action=row.action, at=row.at)
            for row in db.execute(events_stmt).all()
        ]
        return build_checklist(
            now=now,
            intakes=[self._intake_snapshot(row) for row in intakes],
            feedback=[self._feedback_snapshot(row) for row in feedback],
            reports=[
                ReportSnapshot(
                    week_start=row.period_start,
                    intake_count=(
                        int(row.summary.get("intake_count", 0))
                        if isinstance(row.summary.get("intake_count", 0), int)
                        and not isinstance(row.summary.get("intake_count", 0), bool)
                        else 0
                    ),
                )
                for row in reports
            ],
            audit_events=audit_events,
        )

    def generate_weekly_report(
        self,
        db: Session,
        *,
        week_start: date,
        generated_by: UUID | None = None,
        tenant_id: UUID = DEFAULT_TENANT_ID,
        actor: Actor | None = None,
        ip: str | None = None,
    ) -> WeeklyReportResult:
        self._require_shadow()
        if not isinstance(week_start, date) or isinstance(week_start, datetime):
            raise ShadowValidationError("week_start must be a date")
        if week_start.weekday() != 0:
            raise ShadowValidationError("week_start must be a Monday")
        generated_at = _aware_utc(self._clock.now(), "clock")
        start = datetime(week_start.year, week_start.month, week_start.day, tzinfo=UTC)
        end = start + timedelta(days=7)

        intake_rows = list(
            db.execute(
                select(ShadowIntake)
                .where(
                    ShadowIntake.tenant_id == tenant_id,
                    ShadowIntake.occurred_at >= start,
                    ShadowIntake.occurred_at < end,
                )
                .order_by(ShadowIntake.occurred_at, ShadowIntake.id)
            )
            .scalars()
            .all()
        )
        feedback_rows: list[ShadowFeedback] = []
        if intake_rows:
            feedback_rows = list(
                db.execute(
                    select(ShadowFeedback).where(
                        ShadowFeedback.tenant_id == tenant_id,
                        ShadowFeedback.intake_id.in_([row.id for row in intake_rows]),
                    )
                )
                .scalars()
                .all()
            )
        event_rows = db.execute(
            select(AuditLog.action, AuditLog.at).where(
                AuditLog.tenant_id == tenant_id,
                AuditLog.action.in_(sorted(OUTBOUND_ACTIONS)),
                AuditLog.at >= start,
                AuditLog.at < end,
            )
        ).all()
        weekly: WeeklyReport = build_weekly_report(
            week_start=week_start,
            generated_at=generated_at,
            intakes=[self._intake_snapshot(row) for row in intake_rows],
            feedback=[self._feedback_snapshot(row) for row in feedback_rows],
            audit_events=[AuditEventSnapshot(action=row.action, at=row.at) for row in event_rows],
        )
        summary = weekly.to_summary()
        markdown = weekly.to_markdown()
        existing = db.execute(
            select(ShadowWeeklyReport).where(
                ShadowWeeklyReport.tenant_id == tenant_id,
                ShadowWeeklyReport.period_start == week_start,
            )
        ).scalar_one_or_none()
        if existing is None:
            report = ShadowWeeklyReport(
                tenant_id=tenant_id,
                period_start=week_start,
                period_end=weekly.week_end,
                content=markdown,
                summary=summary,
                generated_by=generated_by,
                generated_at=generated_at,
            )
            db.add(report)
            regenerated = False
        else:
            report = existing
            report.period_end = weekly.week_end
            report.content = markdown
            report.summary = summary
            report.generated_by = generated_by
            report.generated_at = generated_at
            regenerated = True
        db.flush()
        self._audit.record(
            db,
            action="shadow.weekly_report_generated",
            actor=actor or self._actor(generated_by),
            subject_type="shadow_weekly_report",
            subject_id=report.id,
            after={
                "week_start": week_start.isoformat(),
                "week_end": weekly.week_end.isoformat(),
                "intake_count": weekly.intake_count,
                "feedback_count": weekly.feedback_count,
                "outbound_event_count": weekly.outbound_event_count,
                "regenerated": regenerated,
            },
            ip=ip,
        )
        return WeeklyReportResult(report=report, regenerated=regenerated)

    def list_weekly_reports(
        self,
        db: Session,
        *,
        tenant_id: UUID = DEFAULT_TENANT_ID,
        limit: int = 100,
    ) -> list[ShadowWeeklyReport]:
        self._require_shadow()
        bounded = max(1, min(limit, 500))
        return list(
            db.execute(
                select(ShadowWeeklyReport)
                .where(ShadowWeeklyReport.tenant_id == tenant_id)
                .order_by(ShadowWeeklyReport.period_start.desc())
                .limit(bounded)
            )
            .scalars()
            .all()
        )

    def get_weekly_report(
        self,
        db: Session,
        *,
        report_id: UUID,
        tenant_id: UUID = DEFAULT_TENANT_ID,
    ) -> ShadowWeeklyReport:
        self._require_shadow()
        report = db.execute(
            select(ShadowWeeklyReport).where(
                ShadowWeeklyReport.id == report_id,
                ShadowWeeklyReport.tenant_id == tenant_id,
            )
        ).scalar_one_or_none()
        if report is None:
            raise ShadowNotFoundError("shadow weekly report not found")
        return report

    # -- checklist and owner sign-off ------------------------------------

    def checklist(self, db: Session, *, tenant_id: UUID = DEFAULT_TENANT_ID) -> Checklist:
        self._require_shadow()
        now = _aware_utc(self._clock.now(), "clock")
        return self._evaluate_checklist(db, tenant_id=tenant_id, now=now)

    def list_go_no_go(
        self, db: Session, *, tenant_id: UUID = DEFAULT_TENANT_ID
    ) -> list[ShadowGoNoGo]:
        self._require_shadow()
        return list(
            db.execute(
                select(ShadowGoNoGo)
                .where(ShadowGoNoGo.tenant_id == tenant_id)
                .order_by(ShadowGoNoGo.signed_at.desc(), ShadowGoNoGo.id.desc())
            )
            .scalars()
            .all()
        )

    def sign_go_no_go(
        self,
        db: Session,
        *,
        decision: object,
        signed_by: UUID,
        actor_role: str,
        notes: object = None,
        tenant_id: UUID = DEFAULT_TENANT_ID,
        actor: Actor | None = None,
        ip: str | None = None,
    ) -> ShadowGoNoGo:
        self._require_shadow()
        if actor_role != "owner":
            raise ShadowPermissionError("only the owner may sign the go/no-go decision")
        if not isinstance(decision, str) or decision not in _DECISIONS:
            raise ShadowValidationError("decision must be go or no_go")
        clean_notes = _clean_text(notes, "notes", max_length=_MAX_NOTES, required=False)
        now = _aware_utc(self._clock.now(), "clock")
        checklist = self._evaluate_checklist(db, tenant_id=tenant_id, now=now)
        if decision == "go" and not checklist.ready:
            raise ShadowChecklistIncompleteError(
                "go/no-go checklist is not ready; a go decision cannot be signed"
            )
        row = ShadowGoNoGo(
            tenant_id=tenant_id,
            decision=decision,
            checklist=checklist.to_dict(),
            notes=clean_notes,
            signed_by=signed_by,
            signed_at=now,
        )
        db.add(row)
        db.flush()
        self._audit.record(
            db,
            action="shadow.go_no_go_signed",
            actor=actor or Actor.user(signed_by),
            subject_type="shadow_go_no_go",
            subject_id=row.id,
            after={
                "decision": decision,
                "ready": checklist.ready,
                "window_days": checklist.window_days,
                "intake_count": checklist.intake_count,
                "feedback_count": checklist.feedback_count,
                "outbound_event_count": checklist.outbound_event_count,
            },
            ip=ip,
        )
        return row


__all__ = [
    "FeedbackResult",
    "IntakeResult",
    "ShadowRunService",
    "WeeklyReportResult",
]
