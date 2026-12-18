"""Deterministic, replayable ads attribution helpers (no LLM, no network)."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from uuid import UUID


def validate_variants(variants: Sequence[str]) -> tuple[str, ...]:
    cleaned = tuple(variant.strip() for variant in variants)
    if len(cleaned) < 2 or len(set(cleaned)) != len(cleaned) or any(not value for value in cleaned):
        raise ValueError("variants must be at least two distinct non-blank labels")
    return cleaned


def assign_variant(test_id: UUID, subject_id: UUID, variants: Sequence[str]) -> str:
    """Stable bucket assignment by SHA-256 of the test and subject ids."""

    cleaned = validate_variants(variants)
    digest = hashlib.sha256(f"{test_id}:{subject_id}".encode()).hexdigest()
    return cleaned[int(digest[:16], 16) % len(cleaned)]


def attribution_key(
    *,
    campaign_id: UUID,
    booking_id: UUID,
    utm_source: str | None,
    utm_medium: str | None,
    utm_campaign: str | None,
    referrer: str | None,
    referral_code: str | None,
) -> str:
    """A canonical, reproducible key for an offline conversion attribution."""

    payload = json.dumps(
        {
            "campaign_id": str(campaign_id),
            "booking_id": str(booking_id),
            "utm_source": utm_source,
            "utm_medium": utm_medium,
            "utm_campaign": utm_campaign,
            "referrer": referrer,
            "referral_code": referral_code,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
