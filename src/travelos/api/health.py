"""Liveness and readiness endpoints."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from travelos import __version__
from travelos.core.config import Mode, Settings
from travelos.pilot.service import PilotService

router = APIRouter(tags=["ops"])


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    service: str
    version: str
    mode: Mode


class ReadyResponse(BaseModel):
    status: Literal["ready"] = "ready"
    service: str
    mode: Mode
    checks: dict[str, str] = Field(default_factory=dict)


def _settings(request: Request) -> Settings:
    return request.app.state.settings  # type: ignore[no-any-return]


@router.get("/health", response_model=HealthResponse)
def health(request: Request) -> HealthResponse:
    """Liveness: the process is up and serving requests."""

    settings = _settings(request)
    return HealthResponse(service=settings.app_name, version=__version__, mode=settings.mode)


@router.get("/ready", response_model=ReadyResponse)
def ready(request: Request) -> ReadyResponse | JSONResponse:
    """Readiness: configuration is valid for the current mode.

    Database and Redis checks are added by their owning tasks (002/004); this
    endpoint must stay cheap because container orchestrators poll it.
    """

    settings = _settings(request)
    if settings.mode is Mode.LIVE:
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
        checks={"config": "ok"},
    )
