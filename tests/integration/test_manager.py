"""Manager: stuck workflows, SLA/DLQ alerts, paging and graduation proposals."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, text

from travelos.approval.models import ApprovalRequest
from travelos.core.db import DEFAULT_TENANT_ID
from travelos.core.models import AutonomyMetric, HumanTask, OutboxEvent
from travelos.inquiry.models import Inquiry
from travelos.manager.adapters import MockPager
from travelos.manager.models import GraduationProposal, ManagerAlert
from travelos.manager.service import ManagerService
from travelos.workflow.models import WorkflowTimer

pytestmark = pytest.mark.integration

NOW = datetime.now(UTC)


def test_stuck_workflows_and_sla_timers_create_idempotent_alerts(db_factory) -> None:
    with db_factory() as db:
        service = ManagerService(db)
        inquiry = Inquiry(
            tenant_id=DEFAULT_TENANT_ID,
            state="RECEIVED",
            trip_type="unknown",
            urgency="normal",
        )
        db.add(inquiry)
        db.flush()
        inquiry.updated_at = NOW - timedelta(hours=3)
        assert service.detect_stuck_workflows(now=NOW, max_age=timedelta(hours=1)) == 1
        assert service.detect_stuck_workflows(now=NOW, max_age=timedelta(hours=1)) == 0

        timer = WorkflowTimer(
            tenant_id=DEFAULT_TENANT_ID,
            name="inquiry.sla",
            subject_type="inquiry",
            subject_id=inquiry.id,
            due_at=NOW - timedelta(minutes=5),
        )
        db.add(timer)
        db.flush()
        assert service.sla_breaches(now=NOW) == 1
        assert service.sla_breaches(now=NOW) == 0

        alerts = db.execute(select(ManagerAlert)).scalars().all()
        assert {alert.kind for alert in alerts} == {"stuck_workflow", "sla_breach"}
        assert db.execute(select(HumanTask.id)).scalars().all() != []


def test_dlq_review_and_mock_paging(db_factory) -> None:
    pager = MockPager()
    with db_factory() as db:
        service = ManagerService(db, pager_adapter=pager)
        event = OutboxEvent(
            tenant_id=DEFAULT_TENANT_ID,
            event_type="outbox:dead_letter",
            payload={"reason": "synthetic_failure"},
            status="dead",
            attempts=3,
            available_at=NOW - timedelta(hours=1),
        )
        db.add(event)
        db.flush()
        assert service.review_dlq(now=NOW) == 1
        assert service.review_dlq(now=NOW) == 0

        alert = db.execute(
            select(ManagerAlert).where(ManagerAlert.kind == "dlq_review")
        ).scalar_one()
        service.page_urgent(alert.id, reason="synthetic_urgent")
        service.page_urgent(alert.id, reason="synthetic_urgent")
        assert len(pager.pages) == 1
        audit = (
            db.execute(text("SELECT action FROM audit_log WHERE action = 'manager.urgent_page'"))
            .scalars()
            .all()
        )
        assert len(audit) == 2


def test_graduation_creates_proposal_only_and_never_changes_policy(db_factory, make_user) -> None:
    user = make_user()
    with db_factory() as db:
        db.add(
            AutonomyMetric(
                tenant_id=DEFAULT_TENANT_ID,
                action_type="message.sales_reply",
                window_start=NOW - timedelta(days=1),
                window_end=NOW,
                proposals=100,
                approved_unchanged=95,
                edited=5,
                rejected=0,
                incidents=0,
            )
        )
        db.flush()
        service = ManagerService(db)
        created = service.graduation_proposals(now=NOW)
        assert len(created) == 1
        proposal = created[0]
        assert proposal.direction == "promote"
        assert proposal.status == "pending_owner"
        assert db.execute(select(ApprovalRequest.id)).scalars().all() == []
        assert db.execute(select(GraduationProposal.id)).scalars().all() != []
        assert db.execute(select(HumanTask.id)).scalars().all() != []

        policy = db.execute(
            text("SELECT level FROM autonomy_policies WHERE action_type = :type"),
            {"type": "message.sales_reply"},
        ).scalar_one_or_none()
        assert policy in (None, "A1")

        decided = service.decide_proposal(proposal.id, reviewer_id=user.id, approved=True)
        assert decided.status == "approved"
        assert decided.decided_by == user.id
        policy_after = db.execute(
            text("SELECT level FROM autonomy_policies WHERE action_type = :type"),
            {"type": "message.sales_reply"},
        ).scalar_one_or_none()
        assert policy_after in (None, "A1")
