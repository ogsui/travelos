"""Deterministic digests: every number carries a query reference."""

from __future__ import annotations

import re

import pytest

from travelos.analytics.digests import (
    build_alerts,
    build_digest,
    build_recommendations,
    render_digest,
)

SUMMARY = {
    "revenue_paise": 200_000,
    "margin_paise": 80_000,
    "margin_bps": 40_000,
    "repeat_rate_bps": 1_500,
    "funnel": [{"day": "2026-12-17", "state": "PRICED", "count": 3}],
    "lead_sources": [{"source": "google", "leads": 2}],
    "campaign_roi": [{"campaign_id": "c-1", "spend_paise": 90_000, "conversions": 3}],
}


def traced_numbers(text: str, values: set[str]) -> set[str]:
    return {token for token in re.findall(r"\d+", text) if token not in values}


def test_every_rendered_number_comes_from_a_traced_metric() -> None:
    digest = build_digest(SUMMARY)
    values = {str(metric.value) for section in digest.sections for metric in section.metrics}
    text = render_digest(digest)
    assert traced_numbers(text, values) == set()
    assert "analytics.revenue_paise" in text
    assert all(metric.query_ref for section in digest.sections for metric in section.metrics)


def test_alerts_use_owner_supplied_thresholds_and_reason_codes() -> None:
    assert build_alerts(SUMMARY, min_margin_bps=50_000, min_repeat_bps=2_000) == (
        "margin_below_threshold",
        "repeat_rate_below_threshold",
    )
    assert build_alerts(SUMMARY, min_margin_bps=10_000, min_repeat_bps=1_000) == ()
    with pytest.raises(ValueError, match="threshold"):
        build_alerts(SUMMARY, min_margin_bps=-1, min_repeat_bps=1_000)


def test_recommendations_reference_metrics_and_never_include_actions() -> None:
    items = build_recommendations(SUMMARY, min_margin_bps=50_000, min_repeat_bps=2_000)
    assert len(items) == 2
    assert all(item.approval_proposed for item in items)
    assert all(item.metric_refs for item in items)
    assert all("apply" not in str(item.approval_proposed) for item in items)
