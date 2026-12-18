"""Manager jobs: alerts, routing, mock paging and graduation proposals."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from travelos.core.audit import Actor, AuditWriter
from travelos.core.clock import Clock, SystemClock
from travelos.core.db import DEFAULT_TENANT_ID
from travelos.core.models import AutonomyMetric, AutonomyPolicy, HumanTask, OutboxEvent
from travelos.inquiry.models import Inquiry
from travelos.manager.adapters import PagerAdapter, pager
from travelos.manager.models import GraduationProposal, ManagerAlert
from travelos.manager.rules import evaluate_graduation, is_stuck
from travelos.workflow.models import WorkflowTimer

_ACTIVE_INQUIRY_STATES = (
    "RECEIVED",
    "PARSED",
    "NEEDS_INFO",
    "SEARCHING",
    "PRICED",
    "PENDING_APPROVAL",
)
_TASK_TYPES = {
    "stuck_workflow": "manager.stuck_workflow",
    "sla_breach": "manager.sla_breach",
    "dlq_review": "manager.dlq_review",
    "routing_digest": "manager.routing_digest",
    "urgent_page": "manager.urgent_page",
}


class ManagerError(RuntimeError):
    """Base class for expected manager failures."""


class ManagerService:
    def __init__(
        self,
        db: Session,
        *,
        tenant_id: UUID = DEFAULT_TENANT_ID,
        audit: AuditWriter | None = None,
        clock: Clock | None = None,
        pager_adapter: PagerAdapter | None = None,
    ) -> None:
        self._db = db
        self._tenant_id = tenant_id
        self._audit = audit or AuditWriter()
        self._clock = clock or SystemClock()
        # No configured pager by default; only paging itself fails closed.
        self._pager = pager_adapter

    def _alert(
        self,
        *,
        kind: str,
        subject_type: str,
        subject_id: UUID,
        severity: str,
        reason_codes: tuple[str, ...],
        details: Mapping[str, object],
        task_assignee: str | None = "agent",
    ) -> bool:
        existing = self._db.execute(
            select(ManagerAlert.id).where(
                ManagerAlert.tenant_id == self._tenant_id,
                ManagerAlert.kind == kind,
                ManagerAlert.subject_id == subject_id,
                ManagerAlert.status == "open",
            )
        ).scalar_one_or_none()
        if existing is not None:
            return False
        alert = ManagerAlert(
            tenant_id=self._tenant_id,
            kind=kind,
            subject_type=subject_type,
            subject_id=subject_id,
            severity=severity,
            status="open",
            reason_codes=list(reason_codes),
            details=details,
        )
        self._db.add(alert)
        self._db.flush()
        if task_assignee is not None:
            self._db.add(
                HumanTask(
                    tenant_id=self._tenant_id,
                    task_type=_TASK_TYPES[kind],
                    subject_type=subject_type,
                    subject_id=subject_id,
                    title=f"Review {kind.replace('_', ' ')} alert",
                    assignee_role=task_assignee,
                    priority="high" if severity == "urgent" else "normal",
                )
            )
        self._audit.record(
            self._db,
            action="manager.alert_raised",
            actor=Actor.system(),
            subject_type=subject_type,
            subject_id=subject_id,
            after={"kind": kind, "reason_codes": list(reason_codes)},
        )
        self._db.flush()
        return True

    def detect_stuck_workflows(self, *, now: datetime, max_age: timedelta) -> int:
        if max_age <= timedelta(0):
            raise ValueError("max_age must be positive")
        rows = self._db.execute(
            select(Inquiry).where(
                Inquiry.tenant_id == self._tenant_id,
                Inquiry.state.in_(_ACTIVE_INQUIRY_STATES),
            )
        ).scalars()
        created = 0
        for inquiry in rows:
            updated = inquiry.updated_at or inquiry.created_at
            if updated is None or not is_stuck(updated, now, max_age=max_age):
                continue
            if self._alert(
                kind="stuck_workflow",
                subject_type="inquiry",
                subject_id=inquiry.id,
                severity="high",
                reason_codes=("no_progress_in_window",),
                details={"state": inquiry.state},
            ):
                created += 1
        return created

    def sla_breaches(self, *, now: datetime) -> int:
        rows = self._db.execute(
            select(WorkflowTimer).where(
                WorkflowTimer.tenant_id == self._tenant_id,
                WorkflowTimer.status == "scheduled",
                WorkflowTimer.due_at <= now,
            )
        ).scalars()
        created = 0
        for timer in rows:
            if self._alert(
                kind="sla_breach",
                subject_type=timer.subject_type,
                subject_id=timer.subject_id,
                severity="high",
                reason_codes=("timer_due",),
                details={"timer": timer.name},
            ):
                created += 1
        return created

    def review_dlq(self, *, now: datetime) -> int:
        del now  # The dead-letter queue has no time filter; a dead event is always reviewable.
        rows = self._db.execute(
            select(OutboxEvent).where(
                OutboxEvent.tenant_id == self._tenant_id, OutboxEvent.status == "dead"
            )
        ).scalars()
        created = 0
        for event in rows:
            if self._alert(
                kind="dlq_review",
                subject_type="outbox_event",
                subject_id=event.id,
                severity="urgent",
                reason_codes=("outbox_dead_letter",),
                details={"event_type": event.event_type, "attempts": event.attempts},
            ):
                created += 1
        return created

    def route_daily_digest(self, *, now: datetime) -> int:
        del now
        counts: dict[tuple[str, str], int] = defaultdict(int)
        for task in self._db.execute(
            select(HumanTask).where(
                HumanTask.tenant_id == self._tenant_id, HumanTask.status == "open"
            )
        ).scalars():
            counts[(task.assignee_role or "unassigned", task.priority)] += 1
        if not counts:
            return 0
        details = {
            f"{role}:{priority}": count for (role, priority), count in sorted(counts.items())
        }
        return int(
            self._alert(
                kind="routing_digest",
                subject_type="manager",
                subject_id=self._tenant_id,
                severity="normal",
                reason_codes=("open_task_summary",),
                details=details,
                task_assignee=None,
            )
        )

    def page_urgent(self, alert_id: UUID, *, reason: str) -> str:
        alert = self._db.execute(
            select(ManagerAlert).where(
                ManagerAlert.id == alert_id, ManagerAlert.tenant_id == self._tenant_id
            )
        ).scalar_one_or_none()
        if alert is None or alert.severity != "urgent":
            raise ManagerError("not_urgent")
        adapter = self._pager if self._pager is not None else pager(False)
        ref = adapter.page(f"page-{alert.id}", reason)
        self._audit.record(
            self._db,
            action="manager.urgent_page",
            actor=Actor.system(),
            subject_type="manager_alert",
            subject_id=alert.id,
            after={"reason": reason, "ref": ref},
        )
        self._db.flush()
        return ref

    def graduation_proposals(self, *, now: datetime) -> tuple[GraduationProposal, ...]:
        horizon = now - timedelta(days=30)
        metrics = self._db.execute(
            select(AutonomyMetric).where(
                AutonomyMetric.tenant_id == self._tenant_id,
                AutonomyMetric.window_end >= horizon,
            )
        ).scalars()
        levels = {
            row.action_type: row.level
            for row in self._db.execute(
                select(AutonomyPolicy).where(AutonomyPolicy.tenant_id == self._tenant_id)
            ).scalars()
        }
        rows = [
            {
                "action_type": row.action_type,
                "proposals": row.proposals,
                "approved_unchanged": row.approved_unchanged,
                "incidents": row.incidents,
                "level": levels.get(row.action_type),
            }
            for row in metrics
        ]
        created: list[GraduationProposal] = []
        for proposal in evaluate_graduation(rows):
            existing = self._db.execute(
                select(GraduationProposal.id).where(
                    GraduationProposal.tenant_id == self._tenant_id,
                    GraduationProposal.action_type == proposal.action_type,
                    GraduationProposal.direction == proposal.direction,
                    GraduationProposal.status == "pending_owner",
                )
            ).scalar_one_or_none()
            if existing is not None:
                continue
            row = GraduationProposal(
                tenant_id=self._tenant_id,
                action_type=proposal.action_type,
                direction=proposal.direction,
                from_level=proposal.from_level,
                to_level=proposal.to_level,
                reason_codes=list(proposal.reason_codes),
                evidence=dict(proposal.evidence),
                status="pending_owner",
            )
            self._db.add(row)
            self._db.flush()
            self._db.add(
                HumanTask(
                    tenant_id=self._tenant_id,
                    task_type="manager.graduation_review",
                    subject_type="graduation_proposal",
                    subject_id=row.id,
                    title="Owner review: autonomy level proposal",
                    assignee_role="owner",
                    priority="normal",
                )
            )
            self._audit.record(
                self._db,
                action="manager.graduation_proposed",
                actor=Actor.system(),
                subject_type="graduation_proposal",
                subject_id=row.id,
                after={"action_type": row.action_type, "direction": row.direction},
            )
            created.append(row)
        self._db.flush()
        return tuple(created)

    def decide_proposal(
        self, proposal_id: UUID, *, reviewer_id: UUID, approved: bool
    ) -> GraduationProposal:
        """Record an owner decision; the policy change uses the existing owner endpoint."""

        row = self._db.execute(
            select(GraduationProposal).where(
                GraduationProposal.id == proposal_id,
                GraduationProposal.tenant_id == self._tenant_id,
            )
        ).scalar_one_or_none()
        if row is None or row.status != "pending_owner":
            raise ManagerError("proposal_not_pending")
        row.status = "approved" if approved else "rejected"
        row.decided_by = reviewer_id
        row.decided_at = self._clock.now()
        self._db.flush()
        self._audit.record(
            self._db,
            action="manager.graduation_decided",
            actor=Actor.user(reviewer_id),
            subject_type="graduation_proposal",
            subject_id=row.id,
            after={"status": row.status, "action_type": row.action_type},
        )
        self._db.flush()
        return row


__all__ = ["ManagerError", "ManagerService"]
