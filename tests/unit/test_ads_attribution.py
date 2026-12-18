"""Deterministic A/B assignment and reproducible conversion attribution."""

from __future__ import annotations

from uuid import UUID

import pytest

from travelos.ads.adapters import AdAction, AdsConfigError, MockAdsAdapter, ads_adapter
from travelos.ads.attribution import assign_variant, attribution_key

CAMPAIGN = UUID("11111111-1111-7111-8111-111111111111")
BOOKING = UUID("22222222-2222-7222-8222-222222222222")
SUBJECT = UUID("33333333-3333-7333-8333-333333333333")
TEST = UUID("44444444-4444-7444-8444-444444444444")


def test_ab_assignment_is_stable_and_uniformly_returned() -> None:
    variants = ("control", "variant-a", "variant-b")
    first = assign_variant(TEST, SUBJECT, variants)
    assert first in variants
    assert assign_variant(TEST, SUBJECT, variants) == first
    assert assign_variant(TEST, UUID("55555555-5555-7555-8555-555555555555"), variants) in variants


def test_ab_assignment_rejects_invalid_variant_lists() -> None:
    with pytest.raises(ValueError, match="variants"):
        assign_variant(TEST, SUBJECT, ("only-one",))
    with pytest.raises(ValueError, match="variants"):
        assign_variant(TEST, SUBJECT, ("a", "a"))
    with pytest.raises(ValueError, match="variants"):
        assign_variant(TEST, SUBJECT, ("a", "  "))


def test_attribution_key_is_reproducible_and_field_sensitive() -> None:
    kwargs = {
        "campaign_id": CAMPAIGN,
        "booking_id": BOOKING,
        "utm_source": "google",
        "utm_medium": "cpc",
        "utm_campaign": "summer",
        "referrer": "https://partner.example.test",
        "referral_code": "FRIEND-20",
    }
    key = attribution_key(**kwargs)
    assert key == attribution_key(**kwargs)
    assert len(key) == 64
    assert attribution_key(**{**kwargs, "referral_code": "OTHER"}) != key


def test_mock_adapter_supports_conversion_upload() -> None:
    adapter = ads_adapter(enabled=True)
    action = AdAction(
        action="conversion_upload",
        campaign_ref=str(CAMPAIGN),
        external_ref=str(BOOKING),
        paise=500_000,
        currency="INR",
        idempotency_key=f"ads-conversion-{BOOKING}",
    )
    assert adapter.apply(action) == adapter.apply(action)
    assert MockAdsAdapter().actions == ()
    with pytest.raises(AdsConfigError):
        ads_adapter(enabled=False)
