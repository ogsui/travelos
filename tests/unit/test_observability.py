"""Deterministic metrics, alert rules, mock backup and deploy gates."""

from __future__ import annotations

import pytest

from travelos.observability.adapters import (
    BackupConfigError,
    DeployConfigError,
    MockBackup,
    MockDeploy,
    backup,
    deployer,
)
from travelos.observability.alerts import evaluate_alerts
from travelos.observability.metrics import Metrics


def test_metrics_are_integer_and_deterministic() -> None:
    metrics = Metrics()
    metrics.increment("messages_received", 3)
    metrics.gauge("queue_depth", 12)
    metrics.observe("approval_latency_ms", 4_500)
    assert metrics.snapshot() == {
        "counters": {"messages_received": 3},
        "gauges": {"queue_depth": 12},
        "histograms": {"approval_latency_ms": (4_500,)},
    }
    with pytest.raises(ValueError, match="negative"):
        metrics.increment("messages_received", -1)


def test_alerts_fire_from_owner_supplied_thresholds() -> None:
    rules = {
        "queue_depth": 10,
        "error_rate_bps": 200,
        "approval_latency_ms": 3_000,
        "llm_cost_paise": 50_000,
        "supplier_failures": 2,
    }
    metrics = {
        "queue_depth": 12,
        "error_rate_bps": 150,
        "approval_latency_ms": 4_500,
        "llm_cost_paise": 10_000,
        "supplier_failures": 3,
    }
    fired = evaluate_alerts(rules, metrics)
    assert {item.kind for item in fired} == {
        "queue_depth_high",
        "approval_latency_high",
        "supplier_unhealthy",
    }
    assert all(item.reason_codes for item in fired)
    with pytest.raises(ValueError, match="threshold"):
        evaluate_alerts({**rules, "queue_depth": 0}, metrics)


def test_backup_port_fails_closed_and_restore_drill_is_deterministic() -> None:
    with pytest.raises(BackupConfigError, match="NEEDS_CONFIG"):
        backup(enabled=False)
    adapter = backup(enabled=True)
    assert isinstance(adapter, MockBackup)
    snapshot = adapter.create("synthetic-snapshot")
    assert adapter.verify(snapshot)
    assert adapter.restore(snapshot) == snapshot
    assert len(adapter.restores) == 1


def test_deploy_port_is_owner_gated_and_fails_closed() -> None:
    with pytest.raises(DeployConfigError, match="NEEDS_CONFIG"):
        deployer(enabled=False)
    adapter = deployer(enabled=True)
    assert isinstance(adapter, MockDeploy)
    with pytest.raises(ValueError, match="owner"):
        adapter.deploy("plan-12345", role="agent")
    assert adapter.deploy("plan-12345", role="owner") == adapter.deploy("plan-12345", role="admin")
    assert adapter.rollback("plan-12345", role="owner") == "rollback:mock:plan-12345"
