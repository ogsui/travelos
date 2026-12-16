"""Pure source-attribution normalisation (CH-3).

Values arrive from a public form and are untrusted data. They are validated,
bounded and stored as-is; nothing here resolves a referral code or claims a
campaign is real. A referrer is reduced to its origin so a query string cannot
smuggle a visitor's email or phone number into the database or audit log.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from urllib.parse import urlsplit

MAX_UTM_LENGTH = 200
MAX_REFERRER_LENGTH = 500
MAX_REFERRAL_CODE_LENGTH = 64
_REFERRAL_CODE = re.compile(r"[A-Za-z0-9_-]+\Z")


@dataclass(frozen=True, slots=True)
class LeadAttribution:
    """Campaign and referral facts claimed by a public-form visitor."""

    utm_source: str | None = None
    utm_medium: str | None = None
    utm_campaign: str | None = None
    utm_term: str | None = None
    utm_content: str | None = None
    referrer: str | None = None
    referral_code: str | None = None

    def as_dict(self) -> dict[str, str | None]:
        return {
            "utm_source": self.utm_source,
            "utm_medium": self.utm_medium,
            "utm_campaign": self.utm_campaign,
            "utm_term": self.utm_term,
            "utm_content": self.utm_content,
            "referrer": self.referrer,
            "referral_code": self.referral_code,
        }


def _as_text(value: object, field: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"{field} must be a string")
    normalized = value.strip()
    if not normalized:
        return None
    if any(ord(char) < 32 or ord(char) == 127 for char in normalized):
        raise ValueError(f"{field} must not contain control characters")
    return normalized


def clean_attribution_value(
    value: object, *, field: str, max_length: int = MAX_UTM_LENGTH
) -> str | None:
    """Trim one bounded attribution value, or None when it is blank."""

    normalized = _as_text(value, field)
    if normalized is not None and len(normalized) > max_length:
        raise ValueError(f"{field} is too long")
    return normalized


def clean_referrer(value: object) -> str | None:
    """Keep only the web origin; drop path, query, fragment and credentials."""

    normalized = _as_text(value, "referrer")
    if normalized is None:
        return None
    if len(normalized) > MAX_REFERRER_LENGTH:
        raise ValueError("referrer is too long")
    parsed = urlsplit(normalized)
    scheme = parsed.scheme.lower()
    if scheme not in {"http", "https"}:
        raise ValueError("referrer must use http or https")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("referrer must not contain credentials")
    host = parsed.hostname
    if not host:
        raise ValueError("referrer must have a host")
    netloc = f"[{host}]" if ":" in host else host
    if parsed.port is not None:
        netloc = f"{netloc}:{parsed.port}"
    return f"{scheme}://{netloc}"


def clean_referral_code(value: object) -> str | None:
    """Trim a code without interpreting or validating it against the CRM."""

    normalized = _as_text(value, "referral_code")
    if normalized is None:
        return None
    if len(normalized) > MAX_REFERRAL_CODE_LENGTH:
        raise ValueError("referral_code is too long")
    if not _REFERRAL_CODE.fullmatch(normalized):
        raise ValueError("referral_code contains unsupported characters")
    return normalized


def parse_attribution(raw: Mapping[str, object]) -> LeadAttribution:
    """Build a validated attribution object from raw form/`urlsearchparams` data."""

    def utm(field: str) -> str | None:
        return clean_attribution_value(raw.get(field), field=field)

    return LeadAttribution(
        utm_source=utm("utm_source"),
        utm_medium=utm("utm_medium"),
        utm_campaign=utm("utm_campaign"),
        utm_term=utm("utm_term"),
        utm_content=utm("utm_content"),
        referrer=clean_referrer(raw.get("referrer")),
        referral_code=clean_referral_code(raw.get("referral_code")),
    )
