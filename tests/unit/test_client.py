"""Unit tests for the typed Python API client (synthetic HTTP only)."""

from __future__ import annotations

import json

import httpx
import pytest

from travelos.client import TravelOSClient, TravelOSClientError


def _transport(handler) -> httpx.MockTransport:
    return httpx.MockTransport(handler)


def test_client_sends_health_and_authenticated_requests() -> None:
    seen: list[tuple[str, str, dict[str, str] | None, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(
            (
                request.method,
                request.url.path,
                dict(request.headers),
                json.loads(request.content) if request.content else None,
            )
        )
        if request.url.path == "/health":
            return httpx.Response(200, json={"status": "ok", "mode": "test"})
        return httpx.Response(200, json={"id": "01940000-0000-7000-8000-000000000001"})

    transport = _transport(handler)
    with TravelOSClient(
        base_url="https://api.example.test",
        token="synthetic-token",
        transport=transport,
    ) as client:
        assert client.health()["status"] == "ok"
        assert (
            client.decide_approval(
                "01940000-0000-7000-8000-000000000001", "approve", reason="Synthetic reason"
            )["id"]
            == "01940000-0000-7000-8000-000000000001"
        )

    assert seen[0][0] == "GET"
    assert seen[0][1] == "/health"
    assert "Authorization" not in seen[0][2]
    assert seen[1][0] == "POST"
    assert seen[1][1] == "/approvals/01940000-0000-7000-8000-000000000001/decision"
    assert seen[1][2]["authorization"] == "Bearer synthetic-token"
    assert seen[1][3] == {"decision": "approve", "reason": "Synthetic reason"}


def test_client_login_without_token_and_draft_edit() -> None:
    seen: list[tuple[str, str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(
            (
                request.method,
                request.url.path,
                json.loads(request.content) if request.content else None,
            )
        )
        return httpx.Response(200, json={"ok": True})

    with TravelOSClient("https://api.example.test", transport=_transport(handler)) as client:
        assert client.login("owner@example.test", "synthetic-password-42") == {"ok": True}
        assert client.update_draft("01940000-0000-7000-8000-0000000000aa", "Edited body") == {
            "ok": True
        }

    assert seen[0] == (
        "POST",
        "/auth/login",
        {"email": "owner@example.test", "password": "synthetic-password-42"},
    )
    assert seen[1] == (
        "PATCH",
        "/drafts/01940000-0000-7000-8000-0000000000aa",
        {"body": "Edited body"},
    )


def test_client_error_is_typed_and_hides_token() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, json={"error": "permission_denied"})

    with (
        TravelOSClient(
            "https://api.example.test",
            token="synthetic-secret-token",
            transport=_transport(handler),
        ) as client,
        pytest.raises(TravelOSClientError) as exc,
    ):
        client.pilot_status()

    assert exc.value.status_code == 403
    assert exc.value.code == "permission_denied"
    assert "synthetic-secret-token" not in str(exc.value)
    assert "403" in str(exc.value)


def test_client_rejects_path_traversal() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("unexpected request")

    with (
        TravelOSClient("https://api.example.test", transport=_transport(handler)) as client,
        pytest.raises(ValueError),
    ):
        client.request("GET", "../secret")
