"""Webhook fixture normalization and signature verification."""

from __future__ import annotations

import hashlib
import hmac
import json
from pathlib import Path

import pytest

from travelos.leads.adapters import LeadSourceConfigError, lead_source, verify_lead_signature
from travelos.leads.normalize import CHANNEL_MAP, normalize

FIXTURES = (
    Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "leads" / "webhook_events.jsonl"
)


def fixture_rows() -> list[dict[str, object]]:
    return [json.loads(line) for line in FIXTURES.read_text(encoding="utf-8").splitlines() if line]


def test_all_webhook_fixtures_normalise() -> None:
    rows = fixture_rows()
    assert len(rows) == 5
    normalized = [normalize(row) for row in rows]
    assert [item.channel for item in normalized] == list(CHANNEL_MAP)
    assert [item.mapped_channel for item in normalized] == [
        "instagram",
        "facebook",
        "web_form",
        "google_business",
        "phone",
    ]
    lead_ad = next(item for item in normalized if item.channel == "lead_ads")
    assert lead_ad.consent_marketing is True
    assert lead_ad.utm_campaign == "lead-form"
    assert lead_ad.referrer == "https://ads.example.test"
    assert all(
        item.referrer != "https://partner.example.test/path?email=alice@example.test"
        for item in normalized
    )


def test_normalize_rejects_untrusted_shapes() -> None:
    base = fixture_rows()[0]
    with pytest.raises(ValueError, match="channel"):
        normalize({**base, "channel": "carrier_pigeon"})
    with pytest.raises(ValueError, match="body"):
        normalize({**base, "body": "   "})
    with pytest.raises(ValueError, match="occurred_at"):
        normalize({**base, "occurred_at": "not-a-date"})
    with pytest.raises(ValueError, match="consent"):
        normalize({**base, "consent_marketing": "yes"})


def test_signature_is_required_and_constant_time() -> None:
    raw = b'{"external_id":"ig-msg-001"}'
    secret = "synthetic-webhook-secret"
    signature = "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    assert verify_lead_signature(raw, secret, signature)
    assert not verify_lead_signature(raw, secret, "sha256=" + "0" * 64)
    assert not verify_lead_signature(raw, "", signature)


def test_lead_source_fails_closed_without_owner_access() -> None:
    with pytest.raises(LeadSourceConfigError, match="NEEDS_CONFIG"):
        lead_source(enabled=False)
    assert lead_source(enabled=True).name == "mock"
