"""Urgent paging port with a deterministic mock and fail-closed config.

No pager service, phone number or credential was supplied. `TODO(owner)`: which
on-call rotation and pager account are authorized, and where the credential
pointer lives. Nothing here sends a real page.
"""

from __future__ import annotations

from typing import Protocol


class PagerConfigError(RuntimeError):
    """Owner paging configuration is missing; fail closed."""


class PagerAdapter(Protocol):
    pages: dict[str, str]

    def page(self, key: str, reason: str) -> str: ...


class MockPager:
    name = "mock"

    def __init__(self) -> None:
        self.pages: dict[str, str] = {}

    def page(self, key: str, reason: str) -> str:
        if len(key) < 8 or not reason.strip():
            raise ValueError("a page needs a key and reason")
        if key not in self.pages:
            self.pages[key] = reason.strip()
        return f"mock-page:{key}"


def pager(enabled: bool) -> PagerAdapter:
    if not enabled:
        raise PagerConfigError(
            "NEEDS_CONFIG: an authorized on-call rotation and pager credential are "
            "required before paging can be enabled"
        )
    return MockPager()
