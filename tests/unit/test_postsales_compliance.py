"""Unit tests for send eligibility (task 024b)."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from travelos.postsales.compliance import (
    SendEligibility,
    check_eligibility,
    within_cap,
    within_window,
)

MORNING = datetime(2026, 12, 16, 10, 0, tzinfo=UTC)
NIGHT = datetime(2026, 12, 16, 22, 0, tzinfo=UTC)


def test_window_is_half_open_and_validated() -> None:
    assert within_window(MORNING, 9, 19)
    assert not within_window(NIGHT, 9, 19)
    assert within_window(MORNING, 10, 11)
    assert not within_window(MORNING, 11, 12)
    with pytest.raises(ValueError):
        within_window(MORNING, 19, 9)


def test_cap_is_strict() -> None:
    assert within_cap(0, 1)
    assert not within_cap(1, 1)
    with pytest.raises(ValueError):
        within_cap(1, 0)


def test_eligibility_collects_all_reasons() -> None:
    result = check_eligibility(
        consent_allowed=False,
        sent_today=2,
        cap=2,
        now=NIGHT,
        start_hour=9,
        end_hour=19,
    )
    assert result == SendEligibility(
        False, ("no_valid_consent", "frequency_cap_reached", "outside_send_window")
    )
    allowed = check_eligibility(
        consent_allowed=True,
        sent_today=1,
        cap=2,
        now=MORNING,
        start_hour=9,
        end_hour=19,
    )
    assert allowed.allowed and allowed.reasons == ()
