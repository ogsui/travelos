"""Ops alerts, backup restore drill and rollback rehearsal in mock mode."""

from __future__ import annotations

import pytest
from sqlalchemy import select, text

from travelos.observability.adapters import MockBackup, MockDeploy
from travelos.observability.models import OpsAlert, OpsDrill
from travelos.observability.service import OpsService

pytestmark = pytest.mark.integration

RULES = {
    "queue_depth": 10,
    "error_rate_bps": 200,
    "approval_latency_ms": 3_000,
    "llm_cost_paise": 50_000,
    "supplier_failures": 2,
}
METRICS = {
    "queue_depth": 12,
    "error_rate_bps": 150,
    "approval_latency_ms": 4_500,
    "llm_cost_paise": 10_000,
    "supplier_failures": 3,
}


def test_alert_evaluation_is_idempotent_and_audited(db_factory) -> None:
    with db_factory() as db:
        service = OpsService(db)
        assert service.evaluate_alerts(RULES, METRICS) == 3
        assert service.evaluate_alerts(RULES, METRICS) == 0
        alerts = db.execute(select(OpsAlert)).scalars().all()
        assert len(alerts) == 3
        assert all(alert.status == "open" for alert in alerts)
        assert (
            db.execute(text("SELECT action FROM audit_log WHERE action = 'ops.alert_raised'"))
            .scalars()
            .all()
            != []
        )


def test_restore_drill_and_rollback_rehearsal_are_recorded(db_factory) -> None:
    backup_adapter = MockBackup()
    deploy_adapter = MockDeploy()
    with db_factory() as db:
        service = OpsService(db, backup_adapter=backup_adapter, deploy_adapter=deploy_adapter)
        first = service.restore_drill("synthetic-snapshot")
        replay = service.restore_drill("synthetic-snapshot")
        assert first.id == replay.id
        assert first.status == "passed"
        assert len(backup_adapter.restores) == 1

        with pytest.raises(ValueError, match="owner"):
            service.rollback_rehearsal("plan-12345", role="agent")
        rollback = service.rollback_rehearsal("plan-12345", role="owner")
        assert rollback.status == "passed"
        assert rollback.external_ref == "rollback:mock:plan-12345"

        drills = db.execute(select(OpsDrill)).scalars().all()
        assert {row.kind for row in drills} == {"backup_restore", "rollback"}
