"""Unit tests for Prometheus text exposition of the integer metrics registry."""

from __future__ import annotations

import pytest

from travelos.observability.metrics import Metrics, render_prometheus


def test_render_prometheus_is_deterministic_and_integer_only() -> None:
    metrics = Metrics()
    metrics.increment("http_requests_total", 3)
    metrics.gauge("queue_depth", 12)
    metrics.observe("approval_latency_ms", 4_500)
    metrics.observe("approval_latency_ms", 500)
    text = render_prometheus(metrics.snapshot())

    assert text == render_prometheus(metrics.snapshot())
    assert "# TYPE http_requests_total counter" in text
    assert "http_requests_total 3" in text
    assert "# TYPE queue_depth gauge" in text
    assert "queue_depth 12" in text
    assert "approval_latency_ms_count 2" in text
    assert "approval_latency_ms_sum_ms 5000" in text
    assert "ENCRYPTION_KEY" not in text


@pytest.mark.parametrize("name", ["bad name", "1counter", "metric-with-dash", ""])
def test_metric_names_are_validated(name: str) -> None:
    metrics = Metrics()
    with pytest.raises(ValueError, match="metric name"):
        metrics.increment(name)
