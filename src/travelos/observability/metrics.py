"""Small in-process metrics registry with integer-only values."""

from __future__ import annotations

from collections import defaultdict


class Metrics:
    def __init__(self) -> None:
        self._counters: dict[str, int] = defaultdict(int)
        self._gauges: dict[str, int] = {}
        self._histograms: dict[str, tuple[int, ...]] = defaultdict(tuple)

    def increment(self, name: str, amount: int = 1) -> None:
        if amount < 0:
            raise ValueError("counter increment cannot be negative")
        self._counters[name] += amount

    def gauge(self, name: str, value: int) -> None:
        self._gauges[name] = value

    def observe(self, name: str, duration_ms: int) -> None:
        if duration_ms < 0:
            raise ValueError("duration cannot be negative")
        self._histograms[name] = (*self._histograms[name], duration_ms)

    def snapshot(self) -> dict[str, object]:
        return {
            "counters": dict(self._counters),
            "gauges": dict(self._gauges),
            "histograms": {key: tuple(values) for key, values in self._histograms.items()},
        }
