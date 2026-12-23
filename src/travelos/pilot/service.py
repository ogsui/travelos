"""Pilot readiness, staged channel enablement and first-two-weeks monitoring."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import cast
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from travelos.approval.matrix import CATALOG, resolve
from travelos.approval.models import ApprovalRequest
from travelos.core.audit import Actor, AuditWriter
from travelos.core.config import Settings, get_settings
from travelos.core.db import DEFAULT_TENANT_ID
from travelos.core.features import FeatureFlagService
from travelos.core.models import AuditLog, AutonomyPolicy, HumanTask
from travelos.observability.models import OpsAlert, OpsDrill
from travelos.pilot.checklist import (
    SCOPE_CHANNELS,
    ReadinessReport,
    checklist_digest,
    evaluate_readiness,
    validate_channel_stage,
    validate_evidence,
    validate_scope,
)
from travelos.pilot.errors import PilotConflictError, PilotPermissionError, PilotReadinessError
from travelos.pilot.models import PilotChannelStage, PilotGoLiveChecklist
from travelos.shadow.models import ShadowGoNoGo

MONITORING_DAYS = 14
OUTBOUND_ACTIONS = (
    "quote.sent",
    "channel.outbound_sent",
    "social.post_published",
    "seo.page_published",
    "postsale.testimonial_published",
)


class _SessionFlagSource:
    """FeatureFlagService source bound to the caller's transaction."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def lookup(self, *, tenant_id: UUID, key: str, scope: str) -> bool | None:
        from travelos.core.models import FeatureFlag

        raw: object = cast(
            object,
            self._db.execute(
                select(FeatureFlag.value).where(
                    FeatureFlag.tenant_id == tenant_id,
                    FeatureFlag.key == key,
                    FeatureFlag.scope == scope,
                )
            ).scalar_one_or_none(),
        )
        if raw is None:
            return None
        enabled = raw.get("enabled") if isinstance(raw, dict) else None
        return enabled if isinstance(enabled, bool) else False


def _now() -> datetime:
    return datetime.now(UTC)


class PilotService:
    """Readiness and staged enablement over stored, audited state only."""

    def __init__(
        self,
        db: Session,
        *,
        settings: Settings | None = None,
        tenant_id: UUID = DEFAULT_TENANT_ID,
        audit: AuditWriter | None = None,
        flags: FeatureFlagService | None = None,
        clock: Callable[[], datetime] = _now,
    ) -> None:
        self._db = db
        self._tenant_id = tenant_id
        self._settings = settings or get_settings()
        self._audit = audit or AuditWriter()
        self._flags = flags or FeatureFlagService(_SessionFlagSource(db), self._settings)
        self._clock = clock

    @staticmethod
    def _require_owner(actor_role: object) -> None:
        if actor_role != "owner":
            raise PilotPermissionError("only the owner may sign go-live evidence or stage channels")

    def sign_checklist(
        self,
        items: object,
        scope: object,
        *,
        actor_id: UUID,
        actor_role: str,
    ) -> tuple[PilotGoLiveChecklist, ReadinessReport]:
        self._require_owner(actor_role)
        evidence = validate_evidence(items)
        clean_scope = validate_scope(scope)
        digest = checklist_digest(evidence, clean_scope)

        existing = self._db.execute(
            select(PilotGoLiveChecklist).where(
                PilotGoLiveChecklist.tenant_id == self._tenant_id,
                PilotGoLiveChecklist.digest == digest,
            )
        ).scalar_one_or_none()
        if existing is not None:
            return existing, self.readiness()

        row = PilotGoLiveChecklist(
            tenant_id=self._tenant_id,
            items=evidence,
            scope=clean_scope,
            digest=digest,
            signed_by=actor_id,
            signed_at=self._clock(),
        )
        self._db.add(row)
        self._db.flush()
        self._audit.record(
            self._db,
            action="pilot.checklist_signed",
            actor=Actor.user(actor_id),
            subject_type="pilot_go_live_checklist",
            subject_id=row.id,
            after={"digest": digest, "item_count": len(evidence)},
        )
        return row, self.readiness()

    def record_channel_stage(
        self,
        channel: object,
        stage_order: object,
        status: object,
        evidence_ref: object,
        *,
        actor_id: UUID,
        actor_role: str,
    ) -> PilotChannelStage:
        self._require_owner(actor_role)
        clean_channel, clean_order, clean_status, clean_ref = validate_channel_stage(
            channel, stage_order, status, evidence_ref
        )
        existing = self._db.execute(
            select(PilotChannelStage).where(
                PilotChannelStage.tenant_id == self._tenant_id,
                PilotChannelStage.channel == clean_channel,
            )
        ).scalar_one_or_none()
        if existing is not None:
            if (
                existing.stage_order == clean_order
                and existing.status == clean_status
                and existing.evidence_ref == clean_ref
            ):
                return existing
            if existing.stage_order != clean_order:
                raise PilotConflictError("channel is already staged at a different order")
            allowed = {
                ("planned", "enabled"),
                ("enabled", "rolled_back"),
                ("rolled_back", "planned"),
            }
            if (existing.status, clean_status) not in allowed:
                raise PilotConflictError(
                    f"channel stage transition {existing.status} -> {clean_status} is not allowed"
                )
            row = existing
        else:
            row = PilotChannelStage(
                tenant_id=self._tenant_id,
                channel=clean_channel,
                stage_order=clean_order,
                status=clean_status,
                evidence_ref=clean_ref,
                decided_by=actor_id,
                decided_at=self._clock(),
            )

        self._check_stage_order(clean_channel, clean_order, clean_status)
        if existing is not None:
            existing.status = clean_status
            existing.evidence_ref = clean_ref
            existing.decided_by = actor_id
            existing.decided_at = self._clock()
        else:
            self._db.add(row)
        self._db.flush()
        self._audit.record(
            self._db,
            action="pilot.channel_stage_recorded",
            actor=Actor.user(actor_id),
            subject_type="pilot_channel_stage",
            subject_id=row.id,
            after={
                "channel": row.channel,
                "stage_order": row.stage_order,
                "status": row.status,
                "decided_by": str(actor_id),
            },
        )
        return row

    def _check_stage_order(self, channel: str, stage_order: int, status: str) -> None:
        stages = (
            self._db.execute(
                select(PilotChannelStage).where(
                    PilotChannelStage.tenant_id == self._tenant_id,
                    PilotChannelStage.channel != channel,
                )
            )
            .scalars()
            .all()
        )
        lower = [row for row in stages if row.stage_order < stage_order]
        if any(row.status != "enabled" for row in lower):
            raise PilotConflictError("earlier channel stages must be enabled first")
        if stage_order > 1 and len(lower) != stage_order - 1:
            raise PilotConflictError("channel stage order cannot skip a stage")
        if status == "enabled":
            enabled = [row for row in stages if row.status == "enabled"]
            if enabled:
                raise PilotConflictError("only one channel may be enabled in the pilot")

    def readiness(self) -> ReadinessReport:
        checklist = self._db.execute(
            select(PilotGoLiveChecklist)
            .where(PilotGoLiveChecklist.tenant_id == self._tenant_id)
            .order_by(
                PilotGoLiveChecklist.signed_at.desc(),
                PilotGoLiveChecklist.created_at.desc(),
                PilotGoLiveChecklist.id.desc(),
            )
            .limit(1)
        ).scalar_one_or_none()

        shadow_rows = (
            self._db.execute(
                select(ShadowGoNoGo)
                .where(ShadowGoNoGo.tenant_id == self._tenant_id)
                .order_by(ShadowGoNoGo.signed_at.desc())
                .limit(20)
            )
            .scalars()
            .all()
        )
        shadow_go = any(
            row.decision == "go" and row.checklist.get("ready") is True for row in shadow_rows
        )

        drills = (
            self._db.execute(
                select(OpsDrill).where(
                    OpsDrill.tenant_id == self._tenant_id,
                    OpsDrill.status == "passed",
                )
            )
            .scalars()
            .all()
        )
        rollback_passed = any(row.kind == "rollback" for row in drills)
        restore_passed = any(row.kind == "backup_restore" for row in drills)

        stored_levels = {
            row.action_type: row.level
            for row in self._db.execute(
                select(AutonomyPolicy).where(AutonomyPolicy.tenant_id == self._tenant_id)
            )
            .scalars()
            .all()
        }
        active_flags = tuple(
            name
            for name in sorted(SCOPE_CHANNELS)
            if self._flags.is_enabled(name, tenant_id=self._tenant_id)
        )
        channel_stages = {
            row.channel: (row.stage_order, row.status)
            for row in self._db.execute(
                select(PilotChannelStage).where(PilotChannelStage.tenant_id == self._tenant_id)
            )
            .scalars()
            .all()
        }
        return evaluate_readiness(
            evidence=checklist.items if checklist else None,
            scope=checklist.scope if checklist else None,
            shadow_go=shadow_go,
            rollback_passed=rollback_passed,
            restore_passed=restore_passed,
            stored_levels=stored_levels,
            active_channel_flags=active_flags,
            channel_stages=channel_stages,
        )

    def assert_live_ready(self) -> None:
        report = self.readiness()
        if not report.ready:
            raise PilotReadinessError(report.missing)

    def locked_actions(self) -> list[dict[str, object]]:
        stored = {
            row.action_type: row.level
            for row in self._db.execute(
                select(AutonomyPolicy).where(AutonomyPolicy.tenant_id == self._tenant_id)
            )
            .scalars()
            .all()
        }
        rows: list[dict[str, object]] = []
        for spec in CATALOG.values():
            if not spec.locked:
                continue
            level = stored.get(spec.action_type)
            decision = resolve(spec.action_type, level=level)
            rows.append(
                {
                    "action_type": spec.action_type,
                    "default_level": spec.default_level.value,
                    "max_level": spec.max_level.value,
                    "owner_only": spec.owner_only,
                    "four_eyes": spec.four_eyes,
                    "stored_level": level,
                    "decision": decision.decision.value,
                    "verified": (
                        (level is None or level == spec.default_level.value)
                        and decision.may_act is False
                    ),
                }
            )
        return rows

    def status(self) -> dict[str, object]:
        checklist = self._db.execute(
            select(PilotGoLiveChecklist)
            .where(PilotGoLiveChecklist.tenant_id == self._tenant_id)
            .order_by(PilotGoLiveChecklist.signed_at.desc())
            .limit(1)
        ).scalar_one_or_none()
        stages = (
            self._db.execute(
                select(PilotChannelStage)
                .where(PilotChannelStage.tenant_id == self._tenant_id)
                .order_by(PilotChannelStage.stage_order)
            )
            .scalars()
            .all()
        )
        return {
            **self.readiness().to_dict(),
            "checklist": (
                {
                    "id": str(checklist.id),
                    "digest": checklist.digest,
                    "signed_by": str(checklist.signed_by),
                    "signed_at": checklist.signed_at.isoformat(),
                    "item_count": len(checklist.items),
                    "scope": checklist.scope,
                }
                if checklist
                else None
            ),
            "channels": [
                {
                    "channel": row.channel,
                    "stage_order": row.stage_order,
                    "status": row.status,
                    "evidence_ref": row.evidence_ref,
                    "decided_by": str(row.decided_by),
                    "decided_at": row.decided_at.isoformat(),
                }
                for row in stages
            ],
            "locked_actions": self.locked_actions(),
        }

    def monitoring(self) -> dict[str, object]:
        """Deterministic first-two-weeks counts. Incident verdict stays human."""

        now = self._clock()
        start = now - timedelta(days=MONITORING_DAYS)
        pending_approvals = self._db.scalar(
            select(func.count(ApprovalRequest.id)).where(
                ApprovalRequest.tenant_id == self._tenant_id,
                ApprovalRequest.status == "pending",
                ApprovalRequest.created_at >= start,
            )
        )
        decided_approvals = self._db.scalar(
            select(func.count(ApprovalRequest.id)).where(
                ApprovalRequest.tenant_id == self._tenant_id,
                ApprovalRequest.status.in_(("approved", "edited", "rejected", "expired")),
                ApprovalRequest.created_at >= start,
            )
        )
        open_tasks = self._db.scalar(
            select(func.count(HumanTask.id)).where(
                HumanTask.tenant_id == self._tenant_id,
                HumanTask.status == "open",
            )
        )
        open_alerts = self._db.scalar(
            select(func.count(OpsAlert.id)).where(
                OpsAlert.tenant_id == self._tenant_id,
                OpsAlert.status == "open",
            )
        )
        audit_rows = (
            self._db.execute(
                select(AuditLog).where(
                    AuditLog.tenant_id == self._tenant_id,
                    AuditLog.at >= start,
                    AuditLog.at <= now,
                )
            )
            .scalars()
            .all()
        )
        outbound_counts = {action: 0 for action in OUTBOUND_ACTIONS}
        auto_approved_locked = 0
        locked_names = {key for key, spec in CATALOG.items() if spec.locked}
        for row in audit_rows:
            if row.action in outbound_counts:
                outbound_counts[row.action] += 1
            if (
                row.action == "approval.auto_approved"
                and isinstance(row.after, dict)
                and row.after.get("action_type") in locked_names
            ):
                auto_approved_locked += 1
        return {
            "window_days": MONITORING_DAYS,
            "period_start": start.date().isoformat(),
            "period_end": now.date().isoformat(),
            "pending_approvals": int(pending_approvals or 0),
            "decided_approvals": int(decided_approvals or 0),
            "open_human_tasks": int(open_tasks or 0),
            "open_ops_alerts": int(open_alerts or 0),
            "outbound_audit_events": outbound_counts,
            "auto_approved_locked_actions": auto_approved_locked,
            "active_channel_flags": [
                name
                for name in sorted(SCOPE_CHANNELS)
                if self._flags.is_enabled(name, tenant_id=self._tenant_id)
            ],
            "checklist_ready": self.readiness().ready,
            "incident_free": None,
            "incident_free_note": "Owner review required; no automatic incident verdict.",
        }


__all__ = ["MONITORING_DAYS", "OUTBOUND_ACTIONS", "PilotService"]
