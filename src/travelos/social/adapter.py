"""PublishAdapter contract and mock implementation (task 028a).

The mock never calls a network. Real adapters need owner-supplied developer
access and official docs; a token_ref is a pointer into the secret store, never
a secret value.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol, runtime_checkable


class PublishError(Exception):
    """Base class for expected publishing failures."""


class TokenExpiredError(PublishError):
    """The stored token pointer's validity has elapsed; refresh by a human."""


@dataclass(frozen=True, slots=True)
class MetricSample:
    """One account-level metric reading. Counts are non-negative integers."""

    metric: str
    value: int
    idempotency_key: str


@runtime_checkable
class MetricsAdapter(Protocol):
    @property
    def name(self) -> str: ...

    def fetch(self, *, account_ref: str, since: datetime) -> Sequence[MetricSample]: ...


class MockMetricsAdapter:
    """Returns caller-supplied synthetic samples; no network call."""

    def __init__(self, samples: Sequence[MetricSample]) -> None:
        self._samples = tuple(samples)

    @property
    def name(self) -> str:
        return "mock"

    def fetch(self, *, account_ref: str, since: datetime) -> Sequence[MetricSample]:
        del account_ref, since
        return self._samples


@runtime_checkable
class PublishAdapter(Protocol):
    @property
    def name(self) -> str: ...

    def publish(self, *, account_ref: str, body: str, idempotency_key: str) -> str: ...


class MockPublishAdapter:
    """Deterministic in-memory publisher. No outbound call, no real post."""

    def __init__(self) -> None:
        self.calls = 0
        self.results: dict[str, str] = {}

    @property
    def name(self) -> str:
        return "mock"

    def publish(self, *, account_ref: str, body: str, idempotency_key: str) -> str:
        self.calls += 1
        existing = self.results.get(idempotency_key)
        if existing is not None:
            return existing
        result = f"mock-publish-{idempotency_key}"
        self.results[idempotency_key] = result
        return result


__all__ = [
    "MetricSample",
    "MetricsAdapter",
    "MockMetricsAdapter",
    "MockPublishAdapter",
    "PublishAdapter",
    "PublishError",
    "TokenExpiredError",
]
