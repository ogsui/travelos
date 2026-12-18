"""Mock ads adapter and fail-closed configuration."""

from __future__ import annotations

import pytest

from travelos.ads.adapters import (
    AdAction,
    AdsConfigError,
    MockAdsAdapter,
    ads_adapter,
)


def action(key: str = "key-12345") -> AdAction:
    return AdAction(
        action="campaign_create",
        campaign_ref="synthetic-campaign",
        external_ref="mock-1",
        paise=100_000,
        currency="INR",
        idempotency_key=key,
    )


def test_adapter_fails_closed_without_owner_access() -> None:
    with pytest.raises(AdsConfigError, match="NEEDS_CONFIG"):
        ads_adapter(enabled=False)


def test_mock_adapter_is_idempotent_and_never_contacts_a_network() -> None:
    adapter = ads_adapter(enabled=True)
    first = adapter.apply(action())
    replay = adapter.apply(action())

    assert first == replay
    assert adapter.actions == (action(),)
    assert adapter.name == "mock"


def test_mock_adapter_rejects_invalid_actions() -> None:
    adapter = MockAdsAdapter()
    with pytest.raises(ValueError, match="idempotency"):
        adapter.apply(action(key="short"))
    with pytest.raises(ValueError, match="action"):
        adapter.apply(
            AdAction(
                action="move_money",
                campaign_ref="c",
                external_ref="r",
                paise=None,
                currency=None,
                idempotency_key="key-12345",
            )
        )
