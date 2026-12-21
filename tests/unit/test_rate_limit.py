"""Rate-limit store and middleware behaviour (task 038)."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from travelos.security.rate_limit import (
    InMemoryRateLimitStore,
    RateLimitDecision,
    RateLimitMiddleware,
    RateLimitRule,
)


class RecordingStore:
    def __init__(self) -> None:
        self.keys: list[str] = []
        self.calls: list[tuple[int, int]] = []

    def check(self, key: str, *, limit: int, window_seconds: int) -> RateLimitDecision:
        self.keys.append(key)
        self.calls.append((limit, window_seconds))
        return RateLimitDecision(allowed=True)


class FailingStore:
    def check(self, key: str, *, limit: int, window_seconds: int) -> RateLimitDecision:
        raise RuntimeError("synthetic store outage")


def build_app(
    store: Any,
    *,
    general: RateLimitRule | None = None,
    auth: RateLimitRule | None = None,
    enabled: bool = True,
) -> FastAPI:
    app = FastAPI()

    @app.get("/health")
    def health() -> dict[str, bool]:
        return {"ok": True}

    @app.get("/items")
    def items() -> dict[str, bool]:
        return {"ok": True}

    @app.post("/auth/login")
    def login() -> dict[str, bool]:
        return {"ok": True}

    app.add_middleware(
        RateLimitMiddleware,
        store=store,
        general=general or RateLimitRule(2, 60),
        auth=auth or RateLimitRule(1, 300),
        enabled=enabled,
    )
    return app


@pytest.mark.parametrize(("limit", "window"), [(0, 60), (1, 0), (-1, 60), (1, -1)])
def test_rule_requires_positive_limit_and_window(limit: int, window: int) -> None:
    with pytest.raises(ValueError):
        RateLimitRule(limit, window)


def test_in_memory_store_slides_the_window_and_reports_retry_after() -> None:
    now = [0.0]
    store = InMemoryRateLimitStore(clock=lambda: now[0])

    assert store.check("client", limit=2, window_seconds=10).allowed
    assert store.check("client", limit=2, window_seconds=10).allowed

    blocked = store.check("client", limit=2, window_seconds=10)
    assert blocked.allowed is False
    assert blocked.retry_after == 10

    now[0] = 5.0
    still_blocked = store.check("client", limit=2, window_seconds=10)
    assert still_blocked.allowed is False
    assert still_blocked.retry_after == 5

    now[0] = 10.0
    assert store.check("client", limit=2, window_seconds=10).allowed
    store.reset()
    assert store.check("client", limit=1, window_seconds=10).allowed


def test_middleware_returns_429_with_retry_after_and_json_error() -> None:
    app = build_app(InMemoryRateLimitStore(), general=RateLimitRule(2, 60))

    with TestClient(app) as client:
        assert client.get("/items").status_code == 200
        assert client.get("/items").status_code == 200
        response = client.get("/items")

    assert response.status_code == 429
    assert response.json() == {"error": "rate_limited"}
    assert int(response.headers["Retry-After"]) >= 1


def test_health_ready_and_options_are_exempt() -> None:
    app = build_app(InMemoryRateLimitStore(), general=RateLimitRule(1, 60))

    with TestClient(app) as client:
        for _ in range(3):
            assert client.get("/health").status_code == 200
            assert client.options("/items").status_code in {200, 405}


def test_auth_requests_use_a_separate_stricter_bucket() -> None:
    store = InMemoryRateLimitStore()
    app = build_app(
        store,
        general=RateLimitRule(5, 60),
        auth=RateLimitRule(1, 300),
    )

    with TestClient(app) as client:
        assert client.post("/auth/login").status_code == 200
        assert client.post("/auth/login").status_code == 429
        # The general bucket was not consumed by the auth requests.
        assert client.get("/items").status_code == 200


def test_middleware_keys_on_a_digest_not_the_raw_client_address() -> None:
    store = RecordingStore()
    app = build_app(store, general=RateLimitRule(10, 60), auth=RateLimitRule(10, 300))

    with TestClient(app, client=("203.0.113.9", 50000)) as client:
        assert client.get("/items").status_code == 200
        assert client.post("/auth/login").status_code == 200

    assert len(store.keys) == 2
    assert all("203.0.113.9" not in key for key in store.keys)
    assert all(len(key) == 64 for key in store.keys)
    assert store.keys[0] != store.keys[1]
    assert store.calls == [(10, 60), (10, 300)]


def test_disabled_middleware_never_calls_the_store() -> None:
    store = RecordingStore()
    app = build_app(store, enabled=False, general=RateLimitRule(1, 60))

    with TestClient(app) as client:
        for _ in range(3):
            assert client.get("/items").status_code == 200

    assert store.keys == []


def test_store_failure_fails_closed_with_503() -> None:
    app = build_app(FailingStore(), general=RateLimitRule(1, 60))

    with TestClient(app) as client:
        response = client.get("/items")

    assert response.status_code == 503
    assert response.json() == {"error": "rate_limiter_unavailable"}
