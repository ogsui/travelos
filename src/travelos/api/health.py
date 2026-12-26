"""Liveness, readiness and metrics endpoints."""

from __future__ import annotations

from collections.abc import Callable
from typing import Literal

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import BaseModel, Field

from travelos import __version__, __version_name__
from travelos.core.config import Mode, Settings
from travelos.observability.metrics import render_prometheus
from travelos.pilot.service import PilotService

router = APIRouter(tags=["ops"])


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    service: str
    version: str
    version_name: str = __version_name__
    mode: Mode


class ReadyResponse(BaseModel):
    status: Literal["ready"] = "ready"
    service: str
    mode: Mode
    checks: dict[str, str] = Field(default_factory=dict)


def _settings(request: Request) -> Settings:
    return request.app.state.settings  # type: ignore[no-any-return]


def database_probe(session_factory: Callable[[], object]) -> None:
    """Fail if PostgreSQL cannot answer a trivial query."""

    from sqlalchemy import text

    with session_factory() as db:  # type: ignore[attr-defined]
        db.execute(text("SELECT 1"))


def redis_probe(url: str) -> None:
    """Fail if Redis cannot answer PING; never log or return the URL."""

    import redis

    client = redis.Redis.from_url(url, socket_connect_timeout=1.0, socket_timeout=1.0)
    try:
        client.ping()
    finally:
        client.close()


def _live_dependencies(request: Request, settings: Settings) -> JSONResponse | None:
    """In live mode, require PostgreSQL and Redis before reporting ready."""

    probes: dict[str, Callable[[], None]] = {
        "database": lambda: database_probe(request.app.state.session_factory),
        "redis": lambda: redis_probe(settings.effective_redis_url),
    }
    override = getattr(request.app.state, "readiness_probes", None)
    if isinstance(override, dict):
        probes.update(override)

    failed: list[str] = []
    for name, probe in probes.items():
        try:
            probe()
        except Exception:
            failed.append(name)
    if failed:
        return JSONResponse(
            status_code=503,
            content={"error": "pilot_dependency_unavailable", "failed": failed},
        )
    return None


@router.get("/health", response_model=HealthResponse)
def health(request: Request) -> HealthResponse:
    """Liveness: the process is up and serving requests."""

    settings = _settings(request)
    return HealthResponse(
        service=settings.app_name,
        version=__version__,
        version_name=__version_name__,
        mode=settings.mode,
    )


@router.get("/ready", response_model=ReadyResponse)
def ready(request: Request) -> ReadyResponse | JSONResponse:
    """Readiness: configuration, live dependencies and go-live gates.

    Test/shadow stay cheap (config only) so local quickstarts work without Redis.
    Live additionally probes PostgreSQL and Redis and re-evaluates the recorded
    go-live checklist before reporting ready.
    """

    settings = _settings(request)
    checks: dict[str, str] = {"config": "ok"}
    if settings.mode is Mode.LIVE:
        dependency_error = _live_dependencies(request, settings)
        if dependency_error is not None:
            return dependency_error
        checks["database"] = "ok"
        checks["redis"] = "ok"
        try:
            with request.app.state.session_factory() as db:
                report = PilotService(db, settings=settings).readiness()
        except Exception:
            return JSONResponse(
                status_code=503,
                content={"error": "pilot_readiness_unavailable"},
            )
        if not report.ready:
            return JSONResponse(
                status_code=503,
                content={"error": "pilot_not_ready", "missing": list(report.missing)},
            )
    return ReadyResponse(
        service=settings.app_name,
        mode=settings.mode,
        checks=checks,
    )


@router.get("/metrics")
def metrics(request: Request) -> PlainTextResponse:
    """Prometheus text exposition of in-process integer metrics (no PII)."""

    registry = getattr(request.app.state, "metrics", None)
    snapshot = registry.snapshot() if registry is not None else {}
    return PlainTextResponse(
        render_prometheus(snapshot),
        media_type="text/plain; version=0.0.4; charset=utf-8",
    )
