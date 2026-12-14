"""Pure, explainable CRM scoring (task 025).

All inputs are booked or stated facts. No LLM, no invented preference: a missing
fact lowers confidence or score instead of being guessed. Thresholds are
engineering defaults recorded in docs/BACKLOG.md for owner tuning.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

REACTIVATION_DAYS = 365
RECENCY_BANDS = (30, 90, 180, 365)
FREQUENCY_BANDS = (1, 2, 4, 8)
MONETARY_BANDS_PAISE = (100_000, 500_000, 2_000_000, 10_000_000)


@dataclass(frozen=True, slots=True)
class RfmScores:
    recency: int
    frequency: int
    monetary: int

    @property
    def total(self) -> int:
        return self.recency + self.frequency + self.monetary

    def reasons(self) -> tuple[str, ...]:
        return (
            f"recency band {self.recency}",
            f"frequency band {self.frequency}",
            f"monetary band {self.monetary}",
        )


def _band(value: int, bands: tuple[int, ...]) -> int:
    """Lower values get lower scores; a missing fact scores 1."""

    if value <= 0:
        return 1
    return 1 + sum(value >= threshold for threshold in bands)


def rfm_scores(*, recency_days: int | None, bookings: int, customer_paise: int) -> RfmScores:
    recency = _band(365 - min(max(recency_days or 365, 0), 365), (30, 60, 150, 335))
    frequency = _band(bookings, FREQUENCY_BANDS)
    monetary = _band(customer_paise, MONETARY_BANDS_PAISE)
    return RfmScores(recency=recency, frequency=frequency, monetary=monetary)


def segment_label(scores: RfmScores) -> str:
    """Deterministic labels from the same bands used to explain the score."""

    if scores.recency >= 4 and scores.monetary >= 4:
        return "champion"
    if scores.recency >= 4 and scores.frequency >= 3:
        return "loyal"
    if scores.recency == 1 and scores.frequency >= 3:
        return "at_risk"
    if scores.recency <= 2 and scores.frequency <= 2:
        return "dormant"
    return "developing"


def lead_score(
    *,
    stated_fields: int,
    missing_fields: int,
    urgency: str,
    budget_paise: int | None,
) -> int:
    """Score only stated facts. Unknown budget or urgency never adds points."""

    score = min(max(stated_fields, 0), 10) * 5
    score -= min(max(missing_fields, 0), 10) * 3
    if urgency == "high":
        score += 10
    elif urgency in ("low", "normal"):
        score += 2
    if isinstance(budget_paise, int) and budget_paise > 0:
        score += 5
    return max(score, 0)


def is_reactivation(*, last_booking: date | None, now: date) -> bool:
    if last_booking is None:
        return False
    return (now - last_booking).days >= REACTIVATION_DAYS


__all__ = [
    "REACTIVATION_DAYS",
    "RfmScores",
    "is_reactivation",
    "lead_score",
    "rfm_scores",
    "segment_label",
]
