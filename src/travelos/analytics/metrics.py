"""Pure, integer-only metric helpers (no LLM, no floating money)."""

from __future__ import annotations

from datetime import datetime

_MARGIN_ROLES = frozenset({"owner", "accountant"})


def basis_points(numerator: int, denominator: int) -> int | None:
    if denominator <= 0:
        return None
    return numerator * 10_000 // denominator


def cac_paise(spend_paise: int, conversions: int) -> int | None:
    if conversions < 1:
        return None
    return spend_paise // conversions


def first_response_seconds(inbound_at: datetime, outbound_at: datetime) -> int:
    return max(0, int((outbound_at - inbound_at).total_seconds()))


def margin_visible(role: str) -> bool:
    return role in _MARGIN_ROLES
