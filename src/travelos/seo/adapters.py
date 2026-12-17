"""Search Console port with a deterministic mock and fail-closed config.

No real API is implemented: the owner has not supplied official documentation,
an authorized Search Console property or a credential-store entry. `TODO(owner)`:
which property and service account are authorized, the official API scopes and
quotas, and where the credential pointer lives. Until then `search_console_port`
refuses to produce a real adapter with NEEDS_CONFIG.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


@dataclass(frozen=True, slots=True)
class QueryRow:
    query: str
    impressions: int
    clicks: int

    def __post_init__(self) -> None:
        if not self.query.strip() or self.impressions < 0 or self.clicks < 0:
            raise ValueError("invalid Search Console query row")


class SearchConsoleError(RuntimeError):
    """Base class for Search Console failures."""


class SearchConsoleConfigError(SearchConsoleError):
    """Owner access is absent; fail closed."""


class SearchConsolePort(Protocol):
    name: str

    def top_queries(self, since: datetime, limit: int) -> tuple[QueryRow, ...]: ...


class MockSearchConsole:
    """Deterministic synthetic queries; never contacts Google."""

    name = "mock"

    def __init__(self, rows: Sequence[QueryRow] | None = None) -> None:
        self._rows = (
            tuple(rows)
            if rows is not None
            else (
                QueryRow("synthetic family holiday query", 120, 5),
                QueryRow("synthetic destination guide query", 80, 3),
            )
        )

    def top_queries(self, since: datetime, limit: int) -> tuple[QueryRow, ...]:
        del since  # The mock is time-independent by design.
        if limit < 1:
            raise ValueError("limit must be positive")
        return tuple(sorted(self._rows, key=lambda row: (-row.impressions, row.query))[:limit])


def search_console_port(enabled: bool) -> SearchConsolePort:
    """Return the mock only when the owner explicitly enabled this source."""

    if not enabled:
        raise SearchConsoleConfigError(
            "NEEDS_CONFIG: Search Console access, official API docs and an authorized "
            "property are required before topic collection can run"
        )
    return MockSearchConsole()
