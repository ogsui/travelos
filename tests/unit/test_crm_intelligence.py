"""Unit tests for explainable CRM scoring (task 025)."""

from __future__ import annotations

from datetime import date

from travelos.crm.intelligence import (
    REACTIVATION_DAYS,
    is_reactivation,
    lead_score,
    rfm_scores,
    segment_label,
)


def test_rfm_is_deterministic_and_explainable() -> None:
    first = rfm_scores(recency_days=10, bookings=5, customer_paise=600_000)
    second = rfm_scores(recency_days=10, bookings=5, customer_paise=600_000)
    assert first == second
    assert first.recency > 1 and first.frequency > 1 and first.monetary > 1
    assert len(first.reasons()) == 3
    assert all(
        str(score) in reason
        for score, reason in zip(
            (first.recency, first.frequency, first.monetary), first.reasons(), strict=True
        )
    )


def test_missing_facts_score_low_not_guessed() -> None:
    missing = rfm_scores(recency_days=None, bookings=0, customer_paise=0)
    assert (missing.recency, missing.frequency, missing.monetary) == (1, 1, 1)
    assert segment_label(missing) == "dormant"


def test_lead_score_uses_only_stated_facts() -> None:
    known = lead_score(stated_fields=4, missing_fields=1, urgency="high", budget_paise=100_000)
    unknown = lead_score(stated_fields=4, missing_fields=1, urgency="unknown", budget_paise=None)
    assert known - unknown == 15
    assert lead_score(stated_fields=0, missing_fields=10, urgency="low", budget_paise=None) == 0


def test_reactivation_threshold() -> None:
    now = date(2026, 12, 15)
    assert is_reactivation(last_booking=now.replace(year=2025), now=now)
    assert not is_reactivation(
        last_booking=date.fromordinal(now.toordinal() - REACTIVATION_DAYS + 1), now=now
    )
    assert not is_reactivation(last_booking=None, now=now)
