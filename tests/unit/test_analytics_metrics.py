"""Pure deterministic analytics helpers."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from travelos.analytics.metrics import (
    basis_points,
    cac_paise,
    first_response_seconds,
    margin_visible,
)


def test_basis_points_and_cac_use_integer_arithmetic() -> None:
    assert basis_points(1, 4) == 2500
    assert basis_points(1, 3) == 3333
    assert basis_points(1, 0) is None
    assert cac_paise(90_000, 3) == 30_000
    assert cac_paise(90_000, 0) is None


def test_response_time_is_non_negative_and_whole_seconds() -> None:
    start = datetime(2026, 12, 17, 9, 0, tzinfo=UTC)
    assert first_response_seconds(start, start + timedelta(seconds=95)) == 95
    assert first_response_seconds(start, start - timedelta(seconds=5)) == 0


def test_margins_are_visible_only_to_finance_roles() -> None:
    assert margin_visible("owner")
    assert margin_visible("accountant")
    assert not margin_visible("agent")
    assert not margin_visible("admin")
