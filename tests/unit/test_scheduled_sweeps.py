"""Unit tests for fail-closed scheduled beat sweeps."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

import pytest

from travelos.core import config
from travelos.worker import tasks as worker_tasks
from travelos.worker.celery_app import celery_app

SCHEDULE = celery_app.conf.beat_schedule


def test_beat_schedule_includes_cli_only_sweeps() -> None:
    assert SCHEDULE["seo-refresh"]["task"] == "travelos.seo.refresh"
    assert SCHEDULE["manager-sweep"]["task"] == "travelos.manager.sweep"
    assert SCHEDULE["analytics-weekly-digest"]["task"] == "travelos.analytics.digest"


def test_scheduled_sweeps_fail_closed_without_owner_thresholds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = config.Settings(_env_file=None)
    monkeypatch.setattr(config, "get_settings", lambda: settings)
    monkeypatch.setattr(worker_tasks, "get_settings", lambda: settings)

    manager = worker_tasks.scheduled_manager_sweep()
    assert manager == {"status": "needs_config", "missing": ["MANAGER_MAX_STUCK_AGE_MINUTES"]}

    digest = worker_tasks.scheduled_weekly_digest()
    assert digest == {
        "status": "needs_config",
        "missing": [
            "DIGEST_MIN_MARGIN_BPS",
            "DIGEST_MIN_REPEAT_BPS",
            "DIGEST_OWNER_USER_ID",
        ],
    }


def test_seo_refresh_scheduled_task_creates_human_tasks_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from travelos.seo import service as seo_service

    monkeypatch.setattr(seo_service.SeoService, "create_refresh_tasks", lambda self, *, now: 2)
    monkeypatch.setattr(worker_tasks, "build_session_factory", lambda engine: object())
    monkeypatch.setattr(worker_tasks, "session_scope", lambda factory: _noop_scope())

    assert worker_tasks.scheduled_seo_refresh() == {"created": 2}


class _noop_scope:
    def __enter__(self) -> object:
        return object()

    def __exit__(self, *_exc: object) -> None:
        return None


def test_configured_scheduled_sweeps_run_without_outbound_delivery(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner_id = UUID("01990000-0000-7000-8000-000000000001")
    settings = config.Settings(
        _env_file=None,
        manager_max_stuck_age_minutes=30,
        digest_min_margin_bps=1000,
        digest_min_repeat_bps=500,
        digest_owner_user_id=owner_id,
    )
    monkeypatch.setattr(worker_tasks, "get_settings", lambda: settings)
    monkeypatch.setattr(worker_tasks, "build_session_factory", lambda engine: object())
    monkeypatch.setattr(worker_tasks, "session_scope", lambda factory: _noop_scope())

    from travelos.analytics import service as analytics_service
    from travelos.manager import service as manager_service

    monkeypatch.setattr(
        manager_service.ManagerService, "detect_stuck_workflows", lambda self, **_: 1
    )
    monkeypatch.setattr(manager_service.ManagerService, "sla_breaches", lambda self, **_: 2)
    monkeypatch.setattr(manager_service.ManagerService, "review_dlq", lambda self, **_: 3)
    monkeypatch.setattr(manager_service.ManagerService, "route_daily_digest", lambda self, **_: 4)
    monkeypatch.setattr(
        manager_service.ManagerService, "graduation_proposals", lambda self, **_: []
    )
    monkeypatch.setattr(
        analytics_service.AnalyticsDigestService,
        "build_weekly_digest",
        lambda self, **_: type("Digest", (), {"id": owner_id})(),
    )
    monkeypatch.setattr(
        analytics_service.AnalyticsDigestService,
        "create_recommendations",
        lambda self, **_: [],
    )
    monkeypatch.setattr(
        analytics_service.AnalyticsDigestService,
        "deliver_digest",
        lambda *_a, **_k: pytest.fail("scheduled digest must never send"),
    )

    assert worker_tasks.scheduled_manager_sweep() == {
        "status": "ok",
        "stuck": 1,
        "sla": 2,
        "dlq": 3,
        "routing": 4,
        "proposals": 0,
    }
    assert worker_tasks.scheduled_weekly_digest() == {
        "status": "ok",
        "digest_id": str(owner_id),
        "recommendations": 0,
        "delivered": False,
    }
    assert isinstance(datetime.now(UTC), datetime)
