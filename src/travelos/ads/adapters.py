"""Ads port with a deterministic mock and fail-closed configuration.

No real Google Ads or Meta Ads API is implemented. The owner has not supplied
accounts, developer tokens, official documentation or billing caps. `TODO(owner)`:
which ad accounts are authorized, their absolute daily/monthly billing caps,
developer token storage, and whether offline conversions are permitted. Until
then no adapter other than the mock can be built and no network call is made.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

_ALLOWED_ACTIONS = frozenset({"campaign_create", "pause", "conversion_upload"})


class AdsError(RuntimeError):
    """Base class for expected ads failures."""


class AdsConfigError(AdsError):
    """Owner configuration is missing; fail closed."""


@dataclass(frozen=True, slots=True)
class AdAction:
    """One idempotent ads operation. Budget increases are never an AdAction."""

    action: str
    campaign_ref: str
    external_ref: str
    paise: int | None
    currency: str | None
    idempotency_key: str

    def __post_init__(self) -> None:
        if self.action not in _ALLOWED_ACTIONS:
            raise ValueError(f"unsupported ads action: {self.action!r}")
        if len(self.idempotency_key) < 8:
            raise ValueError("idempotency key must be at least 8 characters")
        if not self.campaign_ref.strip() or not self.external_ref.strip():
            raise ValueError("campaign and external references are required")
        if self.paise is not None and self.paise < 0:
            raise ValueError("paise cannot be negative")


class AdsAdapter(Protocol):
    name: str

    @property
    def actions(self) -> tuple[AdAction, ...]: ...

    def apply(self, action: AdAction) -> str: ...


class MockAdsAdapter:
    """Records actions in memory; never contacts an ad platform."""

    name = "mock"

    def __init__(self) -> None:
        self._actions: dict[str, AdAction] = {}

    @property
    def actions(self) -> tuple[AdAction, ...]:
        return tuple(self._actions.values())

    def apply(self, action: AdAction) -> str:
        # Validation happens in AdAction.__post_init__ even on a replay.
        if action.idempotency_key in self._actions:
            previous = self._actions[action.idempotency_key]
            if previous != action:
                raise ValueError("idempotency key reused for a different action")
        else:
            self._actions[action.idempotency_key] = action
        return f"mock:{action.idempotency_key}"


def ads_adapter(enabled: bool, actions: Sequence[AdAction] = ()) -> AdsAdapter:
    """Return the mock only when the owner explicitly enabled this integration."""

    if not enabled:
        raise AdsConfigError(
            "NEEDS_CONFIG: ad accounts, developer tokens, official API docs and "
            "absolute billing caps are required before any adapter can be used"
        )
    adapter = MockAdsAdapter()
    for action in actions:
        adapter.apply(action)
    return adapter
