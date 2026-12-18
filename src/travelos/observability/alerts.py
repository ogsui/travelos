"""Alert rules over metrics; every threshold is owner-supplied."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

_KINDS = {
    "queue_depth": ("queue_depth_high", "high"),
    "error_rate_bps": ("error_rate_high", "high"),
    "approval_latency_ms": ("approval_latency_high", "normal"),
    "llm_cost_paise": ("llm_cost_high", "high"),
    "supplier_failures": ("supplier_unhealthy", "high"),
}


@dataclass(frozen=True, slots=True)
class AlertIn:
    kind: str
    severity: str
    reason_codes: tuple[str, ...]
    metric_value: int
    threshold: int


def evaluate_alerts(
    thresholds: Mapping[str, int], metrics: Mapping[str, int]
) -> tuple[AlertIn, ...]:
    if any(value <= 0 for value in thresholds.values()):
        raise ValueError("thresholds must be positive")
    fired: list[AlertIn] = []
    for name, threshold in sorted(thresholds.items()):
        if name not in _KINDS:
            raise ValueError(f"unknown alert rule: {name!r}")
        value = metrics.get(name, 0)
        if value <= threshold:
            continue
        kind, severity = _KINDS[name]
        fired.append(
            AlertIn(
                kind=kind,
                severity=severity,
                reason_codes=(f"{name}_above_threshold",),
                metric_value=value,
                threshold=threshold,
            )
        )
    return tuple(fired)
