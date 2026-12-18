"""Lead source ports with deterministic mocks and fail-closed config.

No real Meta app, Google Business Profile account or phone provider was
supplied. `TODO(owner)`: Meta app review status and webhook secrets, GBP account
access and permitted message scopes, the phone call-log export format, and who
may authorize a real webhook endpoint. Until then no real adapter is built.
"""

from __future__ import annotations

import hashlib
import hmac
from typing import Protocol


class LeadSourceConfigError(RuntimeError):
    """Owner access is absent; fail closed."""


class LeadSourcePort(Protocol):
    name: str


class MockLeadSource:
    """Placeholder source: it yields no data and makes no network call."""

    name = "mock"


def lead_source(enabled: bool) -> LeadSourcePort:
    if not enabled:
        raise LeadSourceConfigError(
            "NEEDS_CONFIG: Meta app review, GBP access, webhook secrets and an "
            "authorized phone call-log source are required for lead capture"
        )
    return MockLeadSource()


def verify_lead_signature(raw_body: bytes, secret: str, header: str | None) -> bool:
    """Constant-time HMAC-SHA256 check; an empty secret always denies."""

    if not secret or not header or not header.startswith("sha256="):
        return False
    supplied = header[len("sha256=") :]
    if len(supplied) != 64:
        return False
    expected = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, supplied)
