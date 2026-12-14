"""Pure send-window and frequency-cap checks (task 024b).

No channel is called here. A missing consent, a full cap or an outside-window
request is refused before any approval or draft is created.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    pass


@dataclass(frozen=True, slots=True)
class SendEligibility:
    allowed: bool
    reasons: tuple[str, ...]

    def to_dict(self) -> dict[str, object]:
        return {"allowed": self.allowed, "reasons": list(self.reasons)}


def within_window(now: datetime, start_hour: int, end_hour: int) -> bool:
    """Half-open [start, end) window in the business timezone's wall clock."""

    if not 0 <= start_hour < end_hour <= 24:
        raise ValueError("invalid send window")
    return start_hour <= now.hour < end_hour


def within_cap(sent_today: int, cap: int) -> bool:
    if cap < 1 or sent_today < 0:
        raise ValueError("cap must be positive and count non-negative")
    return sent_today < cap


def check_eligibility(
    *,
    consent_allowed: bool,
    sent_today: int,
    cap: int,
    now: datetime,
    start_hour: int,
    end_hour: int,
) -> SendEligibility:
    reasons: list[str] = []
    if not consent_allowed:
        reasons.append("no_valid_consent")
    if not within_cap(sent_today, cap):
        reasons.append("frequency_cap_reached")
    if not within_window(now, start_hour, end_hour):
        reasons.append("outside_send_window")
    return SendEligibility(allowed=not reasons, reasons=tuple(reasons))


__all__ = ["SendEligibility", "check_eligibility", "within_cap", "within_window"]
