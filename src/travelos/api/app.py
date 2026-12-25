"""FastAPI application factory and process entry point."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from travelos import __version__
from travelos.ads.api import router as ads_router
from travelos.analytics.api import router as analytics_router
from travelos.api.health import router as health_router
from travelos.api.middleware import RequestContextMiddleware
from travelos.api.routes.admin import router as admin_router
from travelos.api.routes.approvals import autonomy_router
from travelos.api.routes.approvals import router as approvals_router
from travelos.api.routes.auth import router as auth_router
from travelos.api.routes.billing import router as billing_router
from travelos.api.routes.bookings import router as bookings_router
from travelos.api.routes.crm import router as crm_router
from travelos.api.routes.documents import public_router as public_documents_router
from travelos.api.routes.documents import router as documents_router
from travelos.api.routes.drafts import router as drafts_router
from travelos.api.routes.human_tasks import router as human_tasks_router
from travelos.api.routes.payments import router as payments_router
from travelos.approval.service import ApprovalService
from travelos.channels.api import router as channels_router
from travelos.channels.web_form import InMemoryWindowLimiter, RedisWindowLimiter
from travelos.channels.web_form_api import router as web_form_router
from travelos.channels.whatsapp_api import router as whatsapp_router
from travelos.core.audit import AuditWriter
from travelos.core.config import Mode, Settings, get_settings
from travelos.core.db import build_engine, build_session_factory
from travelos.core.features import DatabaseFlagSource, FeatureFlagService
from travelos.core.logging import configure_logging, get_request_id
from travelos.inquiry.api import router as inquiries_router
from travelos.inquiry.parser import InquiryParser
from travelos.llm.factory import build_gateway
from travelos.observability.metrics import Metrics
from travelos.pilot.api import router as pilot_router
from travelos.pilot.startup import assert_live_ready
from travelos.privacy.api import router as privacy_router
from travelos.quotes.presentation import DEFAULT_PRESENTATION_PATH
from travelos.quotes.public_api import router as public_quotes_router
from travelos.quotes.staff_api import router as staff_quotes_router
from travelos.security.rate_limit import (
    InMemoryRateLimitStore,
    RateLimitMiddleware,
    RateLimitRule,
    RedisRateLimitStore,
)
from travelos.security.sessions import AuthSessionService
from travelos.seo.api import router as seo_router
from travelos.shadow.api import router as shadow_router

logger = logging.getLogger("travelos.api")

# Public quote links are read-mostly; this is an abuse ceiling per source
# address, not a policy on how often a customer may look at their own quote.
QUOTE_LINK_LIMIT = 60
QUOTE_LINK_WINDOW_SECONDS = 600


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the ASGI app. Raises at startup if settings violate live rules."""

    resolved = settings or get_settings()
    configure_logging(resolved.log_level, json_output=resolved.log_json)

    engine = build_engine(resolved.effective_database_url)
    session_factory = build_session_factory(engine)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        logger.info(
            "service starting",
            extra={
                "mode": resolved.mode.value,
                "environment": resolved.environment,
                "version": __version__,
                "kill_switches": list(resolved.kill_switches.enabled()),
            },
        )
        try:
            if resolved.mode is Mode.LIVE:
                assert_live_ready(session_factory, resolved)
            yield
        finally:
            for name in ("web_form_rate_limiter", "quote_link_limiter"):
                limiter = getattr(_app.state, name, None)
                if isinstance(limiter, RedisWindowLimiter):
                    limiter.close()
            rate_limit_store = getattr(_app.state, "rate_limit_store", None)
            if isinstance(rate_limit_store, RedisRateLimitStore):
                rate_limit_store.close()
            engine.dispose()
            logger.info("service stopped")

    app = FastAPI(
        title=resolved.app_name,
        version=__version__,
        docs_url=None if resolved.mode is Mode.LIVE else "/docs",
        redoc_url=None,
        openapi_url=None if resolved.mode is Mode.LIVE else "/openapi.json",
        lifespan=lifespan,
    )
    app.state.settings = resolved
    app.state.metrics = Metrics()
    app.state.engine = engine
    app.state.session_factory = session_factory
    app.state.audit = AuditWriter()
    app.state.auth_sessions = AuthSessionService(
        session_factory, ttl=timedelta(minutes=resolved.session_ttl_minutes)
    )
    app.state.feature_flags = FeatureFlagService(DatabaseFlagSource(session_factory), resolved)
    app.state.approvals = ApprovalService.from_settings(resolved)
    app.state.inquiry_parser = InquiryParser(build_gateway(resolved, audit=app.state.audit))
    app.state.web_form_rate_limiter = (
        InMemoryWindowLimiter()
        if resolved.mode is Mode.TEST
        else RedisWindowLimiter.from_url(resolved.effective_redis_url)
    )
    app.state.quote_presentation_path = DEFAULT_PRESENTATION_PATH
    app.state.quote_link_limiter = (
        InMemoryWindowLimiter(limit=QUOTE_LINK_LIMIT, window_seconds=QUOTE_LINK_WINDOW_SECONDS)
        if resolved.mode is Mode.TEST
        else RedisWindowLimiter.from_url(
            resolved.effective_redis_url,
            limit=QUOTE_LINK_LIMIT,
            window_seconds=QUOTE_LINK_WINDOW_SECONDS,
            namespace="quote-link",
        )
    )
    app.state.rate_limit_store = (
        InMemoryRateLimitStore()
        if resolved.mode is Mode.TEST
        else RedisRateLimitStore.from_url(resolved.effective_redis_url)
    )

    # Starlette wraps in reverse registration order: RequestContextMiddleware is
    # outermost, then CORS, then RateLimitMiddleware closest to the app. A 429
    # or 503 from the limiter therefore still receives the request id, security
    # headers and CORS headers added by the outer middleware.
    app.add_middleware(
        RateLimitMiddleware,
        store=app.state.rate_limit_store,
        general=RateLimitRule(
            resolved.rate_limit_general_limit,
            resolved.rate_limit_general_window_seconds,
        ),
        auth=RateLimitRule(
            resolved.rate_limit_auth_limit,
            resolved.rate_limit_auth_window_seconds,
        ),
        enabled=resolved.rate_limit_enabled,
    )

    if resolved.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=resolved.cors_origins,
            allow_credentials=True,
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
            allow_headers=["Authorization", "Content-Type", "X-Request-ID", "X-CSRF-Token"],
        )

    app.add_middleware(
        RequestContextMiddleware,
        secure_cookies=resolved.secure_cookies,
        metrics=app.state.metrics,
    )

    app.include_router(ads_router)
    app.include_router(analytics_router)
    app.include_router(health_router)
    app.include_router(auth_router)
    app.include_router(admin_router)
    app.include_router(approvals_router)
    app.include_router(human_tasks_router)
    app.include_router(drafts_router)
    app.include_router(payments_router)
    app.include_router(bookings_router)
    app.include_router(billing_router)
    app.include_router(documents_router)
    app.include_router(public_documents_router)
    app.include_router(crm_router)
    app.include_router(channels_router)
    app.include_router(web_form_router)
    app.include_router(whatsapp_router)
    app.include_router(inquiries_router)
    app.include_router(autonomy_router)
    app.include_router(staff_quotes_router)
    app.include_router(public_quotes_router)
    app.include_router(seo_router)
    app.include_router(privacy_router)
    app.include_router(shadow_router)
    app.include_router(pilot_router)

    @app.exception_handler(HTTPException)
    async def http_exception(_request: Request, exc: HTTPException) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": exc.detail},
            headers=exc.headers,
        )

    @app.exception_handler(Exception)
    async def unhandled_exception(request: Request, exc: Exception) -> JSONResponse:
        logger.error("unhandled exception", exc_info=exc)
        request_id = getattr(request.state, "request_id", None) or get_request_id()
        return JSONResponse(
            status_code=500,
            content={"error": "internal_server_error", "request_id": request_id},
        )

    return app


app = create_app()
