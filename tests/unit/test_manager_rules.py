"""Pure manager rules: prioritization, stuck detection and graduation."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from travelos.manager.adapters import MockPager, PagerConfigError, pager
from travelos.manager.rules import (
    evaluate_graduation,
    is_stuck,
    priority_rank,
)

NOW = datetime(2026, 12, 18, 9, 0, tzinfo=UTC)


def test_priority_ordering_is_deterministic() -> None:
    assert priority_rank("urgent") < priority_rank("normal") < priority_rank("low")
    with pytest.raises(ValueError, match="priority"):
        priority_rank("invented")


def test_stuck_detection_requires_owner_supplied_age() -> None:
    assert is_stuck(NOW - timedelta(hours=2), NOW, max_age=timedelta(hours=1))
    assert not is_stuck(NOW - timedelta(minutes=30), NOW, max_age=timedelta(hours=1))
    with pytest.raises(ValueError, match="max_age"):
        is_stuck(NOW, NOW, max_age=timedelta(0))


def test_graduation_promotes_only_after_100_clean_instances() -> None:
    rows = [
        {
            "action_type": "message.sales_reply",
            "proposals": 100,
            "approved_unchanged": 95,
            "incidents": 0,
            "level": "A1",
        }
    ]
    result = evaluate_graduation(rows)
    assert [(item.direction, item.to_level) for item in result] == [("promote", "A2")]
    assert all("owner_approval_required" in item.reason_codes for item in result)


def test_graduation_demotes_on_incidents_or_low_rate_without_applying() -> None:
    rows = [
        {
            "action_type": "message.sales_reply",
            "proposals": 60,
            "approved_unchanged": 50,
            "incidents": 1,
            "level": "A2",
        }
    ]
    result = evaluate_graduation(rows)
    assert len(result) == 1
    assert result[0].direction == "demote"
    assert "incidents_in_window" in result[0].reason_codes
    assert result[0].to_level == "A1"
    assert all(not item.applied for item in result)


def test_pager_fails_closed_and_records_mock_pages() -> None:
    with pytest.raises(PagerConfigError, match="NEEDS_CONFIG"):
        pager(enabled=False)
    adapter = pager(enabled=True)
    key = "page-12345"
    assert adapter.page(key, "urgent_task") == adapter.page(key, "urgent_task")
    assert isinstance(adapter, MockPager)
    assert len(adapter.pages) == 1
