"""HTTP surface tests: health, readiness, request IDs and error handling."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from travelos import __version__, __version_name__
from travelos.api.app import create_app
from travelos.core.config import Mode, Settings
from travelos.security.encryption import StaticKeyProvider, set_key_provider

pytestmark = pytest.mark.integration


def test_health(client: TestClient) -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "TravelOS",
        "version": __version__,
        "version_name": __version_name__,
        "mode": "test",
    }


def test_ready(client: TestClient) -> None:
    response = client.get("/ready")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "service": "TravelOS",
        "mode": "test",
        "checks": {"config": "ok"},
    }


def test_request_id_is_generated(client: TestClient) -> None:
    response = client.get("/health")

    request_id = response.headers["X-Request-ID"]
    assert len(request_id) == 32
    assert request_id.isalnum()


def test_request_id_is_echoed_when_valid(client: TestClient) -> None:
    response = client.get("/health", headers={"X-Request-ID": "test-request-123"})

    assert response.headers["X-Request-ID"] == "test-request-123"


def test_request_id_is_replaced_when_invalid(client: TestClient) -> None:
    response = client.get("/health", headers={"X-Request-ID": "<script>alert(1)</script>"})

    assert response.headers["X-Request-ID"] != "<script>alert(1)</script>"
    assert len(response.headers["X-Request-ID"]) == 32


def test_security_headers(client: TestClient) -> None:
    response = client.get("/health")

    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
    assert response.headers["Permissions-Policy"] == "camera=(), microphone=(), geolocation=()"
    assert response.headers["Content-Security-Policy"] == (
        "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
    )
    assert response.headers["Cache-Control"] == "no-store"
    assert "Strict-Transport-Security" not in response.headers


def test_hsts_is_sent_when_secure_cookies_are_required() -> None:
    settings = Settings(
        _env_file=None,
        mode=Mode.TEST,
        public_base_url="https://travelos.example.com",
    )
    assert settings.secure_cookies is True
    app = create_app(settings)

    with TestClient(app) as client:
        response = client.get("/health")

    assert response.headers["Strict-Transport-Security"] == ("max-age=31536000; includeSubDomains")


def test_rate_limit_returns_429_with_retry_after_and_request_context() -> None:
    settings = Settings(
        _env_file=None,
        mode=Mode.TEST,
        rate_limit_general_limit=2,
        rate_limit_general_window_seconds=60,
    )
    app = create_app(settings)

    with TestClient(app) as client:
        assert client.get("/auth/me").status_code == 401
        assert client.get("/auth/me").status_code == 401
        response = client.get("/auth/me", headers={"X-Request-ID": "limited-request-123"})

    assert response.status_code == 429
    assert response.json() == {"error": "rate_limited"}
    assert int(response.headers["Retry-After"]) >= 1
    assert response.headers["X-Request-ID"] == "limited-request-123"
    assert response.headers["Content-Security-Policy"].startswith("default-src 'none'")
    assert response.headers["Cache-Control"] == "no-store"


def test_auth_and_general_rate_limit_buckets_are_separate() -> None:
    settings = Settings(
        _env_file=None,
        mode=Mode.TEST,
        rate_limit_general_limit=10,
        rate_limit_general_window_seconds=60,
        rate_limit_auth_limit=1,
        rate_limit_auth_window_seconds=300,
    )
    app = create_app(settings)

    with TestClient(app) as client:
        assert client.post("/auth/login", json={}).status_code == 422
        limited = client.post("/auth/login", json={})
        assert limited.status_code == 429
        assert limited.json() == {"error": "rate_limited"}
        # The general bucket was not consumed by the auth requests.
        assert client.get("/auth/me").status_code == 401


def test_rate_limit_keeps_cors_headers_for_browser_clients() -> None:
    settings = Settings(
        _env_file=None,
        mode=Mode.TEST,
        cors_origins=["http://localhost:3000"],
        rate_limit_general_limit=1,
        rate_limit_general_window_seconds=60,
    )
    app = create_app(settings)

    with TestClient(app) as client:
        headers = {"Origin": "http://localhost:3000"}
        first = client.get("/auth/me", headers=headers)
        limited = client.get("/auth/me", headers=headers)

    assert first.status_code == 401
    assert first.headers["access-control-allow-origin"] == "http://localhost:3000"
    assert limited.status_code == 429
    assert limited.headers["access-control-allow-origin"] == "http://localhost:3000"
    assert limited.headers["X-Request-ID"]


def test_metrics_endpoint_exposes_integer_counters(client: TestClient) -> None:
    assert client.get("/health").status_code == 200

    response = client.get("/metrics")

    assert response.status_code == 200
    assert "text/plain" in response.headers["content-type"]
    assert "# TYPE http_requests_total counter" in response.text
    assert "http_requests_total " in response.text
    assert "ENCRYPTION_KEY" not in response.text


def test_live_ready_checks_database_and_redis(
    database_url: str, db_factory, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sqlalchemy import text as sql_text

    from travelos.api import health as health_module

    settings = Settings(
        _env_file=None,
        mode=Mode.LIVE,
        live_confirmed=True,
        database_url=database_url,
        redis_url="redis://redis:6379/0",
        secret_key="b" * 40,
        public_base_url="https://travelos.example.com",
        encryption_key="MDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDA=",
        llm_provider_chain=["openai"],
        llm_openai_api_key="sk-synthetic-not-a-real-key",
        llm_openai_model="owner-selected-model",
        llm_daily_budget_paise=1,
        rate_limit_enabled=False,
        kill_switches={"email": True},
    )
    from datetime import UTC, datetime

    from travelos.approval.matrix import CATALOG
    from travelos.core.models import AutonomyPolicy, FeatureFlag, User
    from travelos.observability.models import OpsDrill
    from travelos.pilot.checklist import GO_LIVE_ITEMS
    from travelos.pilot.service import PilotService
    from travelos.shadow.models import ShadowGoNoGo

    now = datetime(2026, 12, 23, 9, 0, tzinfo=UTC)
    with db_factory() as db:
        owner = User(email="owner@example.test", password_hash="synthetic-hash", role="owner")
        db.add(owner)
        db.flush()
        db.add(
            ShadowGoNoGo(
                decision="go", checklist={"ready": True}, signed_by=owner.id, signed_at=now
            )
        )
        db.add(
            OpsDrill(
                kind="rollback",
                digest="rollback:synthetic-plan-v1",
                status="passed",
                external_ref="synthetic-rollback-ref",
                performed_by_role="owner",
            )
        )
        db.add(
            OpsDrill(
                kind="backup_restore",
                digest="synthetic-backup-v1",
                status="passed",
                external_ref="restored:synthetic-backup-v1",
                performed_by_role="system",
            )
        )
        for action, spec in CATALOG.items():
            db.add(AutonomyPolicy(action_type=action, level=spec.default_level.value))
        db.add(FeatureFlag(key="email", value={"enabled": True}))
        service = PilotService(db, clock=lambda: now)
        service.record_channel_stage(
            "email",
            1,
            "enabled",
            "synthetic-owner-enabled-email",
            actor_id=owner.id,
            actor_role="owner",
        )
        service.sign_checklist(
            {item.key: f"synthetic-ref-{item.key}" for item in GO_LIVE_ITEMS},
            {
                "channel": "email",
                "product_reference": "synthetic-product",
                "staff_reference": "synthetic-staff",
                "owner_reference": "synthetic-owner",
            },
            actor_id=owner.id,
            actor_role="owner",
        )
        db.commit()

    def probe_database(factory) -> None:
        with factory() as db:
            db.execute(sql_text("SELECT 1"))

    monkeypatch.setattr(health_module, "database_probe", probe_database)
    monkeypatch.setattr(health_module, "redis_probe", lambda url: None)

    app: FastAPI = create_app(settings)
    set_key_provider(StaticKeyProvider(b"0123456789abcdef0123456789abcdef"))
    try:
        with TestClient(app) as client:
            ready = client.get("/ready")
            assert ready.status_code == 200, ready.text
            assert ready.json()["checks"] == {"config": "ok", "database": "ok", "redis": "ok"}

            def broken_redis(_url: str) -> None:
                raise ConnectionError("synthetic redis outage")

            monkeypatch.setattr(health_module, "redis_probe", broken_redis)
            failed = client.get("/ready")
            assert failed.status_code == 503, failed.text
            assert failed.json() == {
                "error": "pilot_dependency_unavailable",
                "failed": ["redis"],
            }
    finally:
        set_key_provider(None)


def test_docs_available_outside_live(client: TestClient) -> None:
    assert client.get("/docs").status_code == 200
    assert client.get("/openapi.json").status_code == 200


def test_cors_allowlist() -> None:
    settings = Settings(
        _env_file=None,
        mode=Mode.TEST,
        cors_origins=["http://localhost:3000"],
    )
    app = create_app(settings)

    with TestClient(app) as client:
        response = client.get("/health", headers={"Origin": "http://localhost:3000"})

    assert response.headers["access-control-allow-origin"] == "http://localhost:3000"


def test_unhandled_exception_returns_request_id(test_settings: Settings) -> None:
    app = create_app(test_settings)

    @app.get("/boom")
    def boom() -> None:
        raise RuntimeError("synthetic failure for test")

    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/boom", headers={"X-Request-ID": "boom-request-123"})

    assert response.status_code == 500
    assert response.json() == {
        "error": "internal_server_error",
        "request_id": "boom-request-123",
    }


def test_live_hides_docs(database_url: str, db_factory) -> None:
    from datetime import UTC, datetime

    from travelos.approval.matrix import CATALOG
    from travelos.core.models import AutonomyPolicy, FeatureFlag, User
    from travelos.observability.models import OpsDrill
    from travelos.pilot.checklist import GO_LIVE_ITEMS
    from travelos.pilot.service import PilotService
    from travelos.shadow.models import ShadowGoNoGo

    now = datetime(2026, 12, 23, 9, 0, tzinfo=UTC)
    with db_factory() as db:
        owner = User(email="owner@example.test", password_hash="synthetic-hash", role="owner")
        db.add(owner)
        db.flush()
        db.add(
            ShadowGoNoGo(
                decision="go",
                checklist={"ready": True},
                signed_by=owner.id,
                signed_at=now,
            )
        )
        db.add(
            OpsDrill(
                kind="rollback",
                digest="rollback:synthetic-plan-v1",
                status="passed",
                external_ref="synthetic-rollback-ref",
                performed_by_role="owner",
            )
        )
        db.add(
            OpsDrill(
                kind="backup_restore",
                digest="synthetic-backup-v1",
                status="passed",
                external_ref="restored:synthetic-backup-v1",
                performed_by_role="system",
            )
        )
        for action, spec in CATALOG.items():
            db.add(AutonomyPolicy(action_type=action, level=spec.default_level.value))
        db.add(FeatureFlag(key="email", value={"enabled": True}))
        service = PilotService(db, clock=lambda: now)
        service.record_channel_stage(
            "email",
            1,
            "enabled",
            "synthetic-owner-enabled-email",
            actor_id=owner.id,
            actor_role="owner",
        )
        service.sign_checklist(
            {item.key: f"synthetic-ref-{item.key}" for item in GO_LIVE_ITEMS},
            {
                "channel": "email",
                "product_reference": "synthetic-product",
                "staff_reference": "synthetic-staff",
                "owner_reference": "synthetic-owner",
            },
            actor_id=owner.id,
            actor_role="owner",
        )
        db.commit()

    settings = Settings(
        _env_file=None,
        mode=Mode.LIVE,
        live_confirmed=True,
        database_url=database_url,
        redis_url="redis://redis:6379/0",
        secret_key="b" * 40,
        public_base_url="https://travelos.example.com",
        encryption_key="MDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDA=",
        llm_provider_chain=["openai"],
        llm_openai_api_key="sk-synthetic-not-a-real-key",
        llm_openai_model="owner-selected-model",
        llm_daily_budget_paise=1,
        rate_limit_enabled=False,
        kill_switches={"email": True},
    )
    set_key_provider(StaticKeyProvider(b"0123456789abcdef0123456789abcdef"))
    try:
        app: FastAPI = create_app(settings)

        assert app.docs_url is None
        assert app.openapi_url is None
        with TestClient(app) as client:
            assert client.get("/health").json()["mode"] == "live"
            assert client.get("/docs").status_code == 404
    finally:
        set_key_provider(None)
