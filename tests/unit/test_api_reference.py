"""Unit tests for the generated OpenAPI reference."""

from __future__ import annotations

from pathlib import Path

from travelos.api_reference import (
    DEFAULT_OUTPUT,
    render_api_reference,
)
from travelos.api_reference import main as api_reference_main


def test_api_reference_is_deterministic_and_covers_real_routes() -> None:
    first = render_api_reference()
    assert first == render_api_reference()
    assert first.startswith("# TravelOS API reference")
    assert "Generated from `create_app().openapi()`" in first
    for route in (
        "/health",
        "/auth/login",
        "/approvals/{request_id}/decision",
        "/drafts/{draft_id}",
        "/shadow/intakes",
        "/pilot/status",
    ):
        assert f"`{route}`" in first
    assert "ENCRYPTION_KEY" not in first
    assert "synthetic-token" not in first


def test_api_reference_check_detects_stale_file(tmp_path: Path) -> None:
    target = tmp_path / "API_REFERENCE.md"
    assert api_reference_main(["--output", str(target)]) == 0
    assert target.read_text(encoding="utf-8") == render_api_reference()
    assert api_reference_main(["--check", "--output", str(target)]) == 0

    target.write_text("stale", encoding="utf-8")
    assert api_reference_main(["--check", "--output", str(target)]) == 1
    assert api_reference_main(["--output", str(target)]) == 0
    assert target.read_text(encoding="utf-8") == render_api_reference()
    assert DEFAULT_OUTPUT.name == "API_REFERENCE.md"


def test_api_reference_check_fails_when_file_missing(tmp_path: Path) -> None:
    assert api_reference_main(["--check", "--output", str(tmp_path / "missing.md")]) == 1
