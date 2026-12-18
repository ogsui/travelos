"""Pure normalization of untrusted webhook payloads into lead messages."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime

from travelos.crm.fingerprints import normalize_contact_value
from travelos.inquiry.attribution import parse_attribution

CHANNEL_MAP = {
    "instagram_dm": "instagram",
    "messenger": "facebook",
    "lead_ads": "web_form",
    "gbp_message": "google_business",
    "phone_call": "phone",
}


@dataclass(frozen=True, slots=True)
class LeadMessage:
    channel: str
    mapped_channel: str
    external_id: str
    thread_id: str
    body: str
    occurred_at: datetime
    claimed_email: str | None
    claimed_phone: str | None
    utm_source: str | None
    utm_medium: str | None
    utm_campaign: str | None
    utm_term: str | None
    utm_content: str | None
    referrer: str | None
    referral_code: str | None
    consent_marketing: bool


def _text(raw: Mapping[str, object], key: str, max_length: int) -> str:
    value = raw.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{key} must be a non-blank string")
    normalized = value.strip()
    if len(normalized) > max_length:
        raise ValueError(f"{key} is too long")
    return normalized


def _contact(raw: Mapping[str, object], key: str) -> str | None:
    value = raw.get(key)
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        raise ValueError(f"{key} must be a string")
    if key == "claimed_phone":
        return normalize_contact_value("phone", value)
    normalized = value.strip()
    if len(normalized) > 320 or "@" not in normalized or any(char.isspace() for char in normalized):
        raise ValueError("claimed_email is invalid")
    return normalized


def normalize(raw: Mapping[str, object]) -> LeadMessage:
    channel = _text(raw, "channel", 30)
    if channel not in CHANNEL_MAP:
        raise ValueError(f"unsupported lead channel: {channel!r}")
    body = _text(raw, "body", 5000)
    stamp = raw.get("occurred_at")
    try:
        occurred = datetime.fromisoformat(str(stamp))
    except (TypeError, ValueError) as exc:
        raise ValueError("occurred_at must be an ISO timestamp") from exc
    if occurred.tzinfo is None:
        raise ValueError("occurred_at must include a timezone")
    consent = raw.get("consent_marketing", False)
    if not isinstance(consent, bool):
        raise ValueError("consent_marketing must be a boolean")

    attribution = parse_attribution(raw)
    return LeadMessage(
        channel=channel,
        mapped_channel=CHANNEL_MAP[channel],
        external_id=_text(raw, "external_id", 255),
        thread_id=_text(raw, "thread_id", 255),
        body=body,
        occurred_at=occurred.astimezone(UTC),
        claimed_email=_contact(raw, "claimed_email"),
        claimed_phone=_contact(raw, "claimed_phone"),
        utm_source=attribution.utm_source,
        utm_medium=attribution.utm_medium,
        utm_campaign=attribution.utm_campaign,
        utm_term=attribution.utm_term,
        utm_content=attribution.utm_content,
        referrer=attribution.referrer,
        referral_code=attribution.referral_code,
        consent_marketing=consent,
    )
