"""Request rate limiting for the API surface.

Two limits exist, both abuse ceilings rather than business policy:

* a general ceiling for every API request, and
* a stricter ceiling for authentication endpoints, where guessing is cheap.

The limiter keys on a keyed digest of the direct client address, never on the
raw address, so the in-memory and Redis stores hold no direct identifier. A
store failure fails closed: the middleware returns ``503`` rather than letting
unmetered traffic through. ``/health``, ``/ready`` and CORS preflights are
exempt so probes and browsers are not counted as abuse.
"""

from __future__ import annotations

import json
import math
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol, cast
from uuid import uuid4

from redis import Redis
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from travelos.crm.fingerprints import ContactFingerprinter

GENERAL_LIMIT = 600
GENERAL_WINDOW_SECONDS = 60
AUTH_LIMIT = 60
AUTH_WINDOW_SECONDS = 300

EXEMPT_PATHS = frozenset({"/health", "/ready"})
AUTH_PATHS = frozenset({"/auth/login", "/auth/mfa/enroll"})
_RATE_LIMIT_PURPOSE = "http-rate-limit/v1"


@dataclass(frozen=True, slots=True)
class RateLimitRule:
    limit: int
    window_seconds: int

    def __post_init__(self) -> None:
        if self.limit < 1:
            raise ValueError("rate limit must be positive")
        if self.window_seconds < 1:
            raise ValueError("rate limit window must be positive")


@dataclass(frozen=True, slots=True)
class RateLimitDecision:
    allowed: bool
    retry_after: int = 0


class RateLimitStore(Protocol):
    def check(self, key: str, *, limit: int, window_seconds: int) -> RateLimitDecision: ...


class InMemoryRateLimitStore:
    """Deterministic sliding-window limiter for test mode and small deployments."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._events: dict[str, deque[float]] = {}

    def check(self, key: str, *, limit: int, window_seconds: int) -> RateLimitDecision:
        now = self._clock()
        cutoff = now - window_seconds
        with self._lock:
            events = self._events.setdefault(key, deque())
            while events and events[0] <= cutoff:
                events.popleft()
            if len(events) >= limit:
                retry_after = max(1, math.ceil(events[0] + window_seconds - now))
                return RateLimitDecision(allowed=False, retry_after=retry_after)
            events.append(now)
            return RateLimitDecision(allowed=True)

    def reset(self) -> None:
        with self._lock:
            self._events.clear()


# KEYS[1] = bucket key. ARGV = now_ms, window_ms, limit, unique member.
_REDIS_SCRIPT = """
local now = tonumber(ARGV[1])
local window = tonumber(ARGV[2])
local limit = tonumber(ARGV[3])
redis.call('ZREMRANGEBYSCORE', KEYS[1], 0, now - window)
local count = redis.call('ZCARD', KEYS[1])
if count >= limit then
  local oldest = redis.call('ZRANGE', KEYS[1], 0, 0, 'WITHSCORES')
  local retry = window
  if oldest[2] then
    retry = math.ceil(tonumber(oldest[2]) + window - now)
  end
  return {0, retry}
end
redis.call('ZADD', KEYS[1], now, ARGV[4])
redis.call('PEXPIRE', KEYS[1], window)
return {1, 0}
"""


class RedisRateLimitStore:
    """Redis-backed sliding window shared by every API process."""

    def __init__(self, client: Redis[bytes], *, namespace: str = "travelos:rate-limit") -> None:
        self._client = client
        self._namespace = namespace
        self._script = client.register_script(_REDIS_SCRIPT)

    @classmethod
    def from_url(cls, url: str, *, namespace: str = "travelos:rate-limit") -> RedisRateLimitStore:
        return cls(Redis.from_url(url), namespace=namespace)

    def check(self, key: str, *, limit: int, window_seconds: int) -> RateLimitDecision:
        now_ms = int(time.time() * 1000)
        window_ms = window_seconds * 1000
        member = f"{now_ms}:{uuid4().hex}"
        result = cast(
            list[int],
            self._script(
                keys=[f"{self._namespace}:{key}"],
                args=[now_ms, window_ms, limit, member],
            ),
        )
        allowed = int(result[0]) == 1
        return RateLimitDecision(allowed=allowed, retry_after=0 if allowed else int(result[1]))

    def close(self) -> None:
        self._client.close()


class RateLimitMiddleware:
    """Enforce per-client ceilings before the application handles a request."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        store: RateLimitStore,
        general: RateLimitRule = RateLimitRule(GENERAL_LIMIT, GENERAL_WINDOW_SECONDS),
        auth: RateLimitRule = RateLimitRule(AUTH_LIMIT, AUTH_WINDOW_SECONDS),
        enabled: bool = True,
        fingerprinter: ContactFingerprinter | None = None,
    ) -> None:
        self.app = app
        self._store = store
        self._general = general
        self._auth = auth
        self._enabled = enabled
        self._fingerprinter = fingerprinter or ContactFingerprinter()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if not self._enabled or scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        method = str(scope.get("method", "GET")).upper()
        path = str(scope.get("path", "/"))
        if method == "OPTIONS" or path in EXEMPT_PATHS:
            await self.app(scope, receive, send)
            return

        client = scope.get("client")
        host = client[0] if isinstance(client, tuple) and client else "unknown"
        scope_name = "auth" if path in AUTH_PATHS else "general"
        key = self._fingerprinter.keyed_digest(_RATE_LIMIT_PURPOSE, f"{scope_name}:{host}".encode())
        rule = self._auth if scope_name == "auth" else self._general
        try:
            decision = self._store.check(key, limit=rule.limit, window_seconds=rule.window_seconds)
        except Exception:
            await _respond(
                scope,
                receive,
                send,
                status=503,
                payload={"error": "rate_limiter_unavailable"},
            )
            return

        if not decision.allowed:
            await _respond(
                scope,
                receive,
                send,
                status=429,
                payload={"error": "rate_limited"},
                headers=[(b"retry-after", str(decision.retry_after).encode("ascii"))],
            )
            return

        await self.app(scope, receive, send)


async def _respond(
    scope: Scope,
    receive: Receive,
    send: Send,
    *,
    status: int,
    payload: dict[str, str],
    headers: list[tuple[bytes, bytes]] | None = None,
) -> None:
    del scope, receive
    body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    base_headers = [
        (b"content-type", b"application/json"),
        (b"content-length", str(len(body)).encode("ascii")),
    ]
    message: Message = {
        "type": "http.response.start",
        "status": status,
        "headers": [*base_headers, *(headers or [])],
    }
    await send(message)
    await send({"type": "http.response.body", "body": body})


__all__ = [
    "AUTH_LIMIT",
    "AUTH_PATHS",
    "AUTH_WINDOW_SECONDS",
    "EXEMPT_PATHS",
    "GENERAL_LIMIT",
    "GENERAL_WINDOW_SECONDS",
    "InMemoryRateLimitStore",
    "RateLimitDecision",
    "RateLimitMiddleware",
    "RateLimitRule",
    "RateLimitStore",
    "RedisRateLimitStore",
]
