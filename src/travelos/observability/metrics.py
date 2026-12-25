"""Small in-process metrics registry with integer-only values."""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Mapping
from typing import Any

_NAME_PATTERN = re.compile(r"^[A-Za-z_:][A-Za-z0-9_:]*$")


def _validate_name(name: str) -> None:
    if not isinstance(name, str) or not _NAME_PATTERN.fullmatch(name):
        raise ValueError(f"invalid metric name {name!r}: expected [A-Za-z_:][A-Za-z0-9_:]*")


class Metrics:
    def __init__(self) -> None:
        self._counters: dict[str, int] = defaultdict(int)
        self._gauges: dict[str, int] = {}
        self._histograms: dict[str, tuple[int, ...]] = defaultdict(tuple)

    def increment(self, name: str, amount: int = 1) -> None:
        _validate_name(name)
        if amount < 0:
            raise ValueError("counter increment cannot be negative")
        self._counters[name] += amount

    def gauge(self, name: str, value: int) -> None:
        _validate_name(name)
        self._gauges[name] = value

    def observe(self, name: str, duration_ms: int) -> None:
        _validate_name(name)
        if duration_ms < 0:
            raise ValueError("duration cannot be negative")
        self._histograms[name] = (*self._histograms[name], duration_ms)

    def snapshot(self) -> dict[str, object]:
        return {
            "counters": dict(self._counters),
            "gauges": dict(self._gauges),
            "histograms": {key: tuple(values) for key, values in self._histograms.items()},
        }


def render_prometheus(snapshot: Mapping[str, Any]) -> str:
    """Render integer metrics as Prometheus text exposition (version 0.0.4).

    Observations are exposed as exact ``_count`` and ``_sum_ms`` gauges rather
    than invented histogram buckets. Names were validated at write time.
    """

    lines: list[str] = []
    for name, value in sorted(snapshot.get("counters", {}).items()):
        lines.extend([f"# TYPE {name} counter", f"{name} {int(value)}"])
    for name, value in sorted(snapshot.get("gauges", {}).items()):
        lines.extend([f"# TYPE {name} gauge", f"{name} {int(value)}"])
    for name, values in sorted(snapshot.get("histograms", {}).items()):
        samples = tuple(int(item) for item in values)
        lines.extend(
            [
                f"# TYPE {name}_count gauge",
                f"{name}_count {len(samples)}",
                f"# TYPE {name}_sum_ms gauge",
                f"{name}_sum_ms {sum(samples)}",
            ]
        )
    return "\n".join(lines) + ("\n" if lines else "")


__all__ = ["Metrics", "render_prometheus"]
