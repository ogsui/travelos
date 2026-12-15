"""PublishAdapter contract and mock implementation (task 028a).

The mock never calls a network. Real adapters need owner-supplied developer
access and official docs; a token_ref is a pointer into the secret store, never
a secret value.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable


class PublishError(Exception):
    """Base class for expected publishing failures."""


class TokenExpiredError(PublishError):
    """The stored token pointer's validity has elapsed; refresh by a human."""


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


__all__ = ["MockPublishAdapter", "PublishAdapter", "PublishError", "TokenExpiredError"]
