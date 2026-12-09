"""Unit tests for the mock payment adapter and payload guards (task 019a)."""

from __future__ import annotations

import hashlib
import hmac
import json
from datetime import UTC, datetime, timedelta

import pytest

from travelos.core.db import Base
from travelos.payments.adapter import MockGateway, verify_signature

SECRET = "synthetic-webhook-secret"
NOW = datetime(2026, 12, 8, 9, 0, tzinfo=UTC)


def signed(payload: dict[str, object], secret: str = SECRET) -> tuple[bytes, str]:
    raw = json.dumps(payload).encode()
    return raw, "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()


def test_mock_gateway_creates_only_an_obviously_fake_hosted_link() -> None:
    link = MockGateway().create_link(
        schedule_id="schedule-1",
        total_paise=108_400,
        currency="INR",
        expires_at=NOW + timedelta(hours=24),
    )

    assert link.gateway_ref.startswith("mock-")
    assert link.url.startswith("https://payments.invalid/mock/")
    assert "card" not in link.url.lower()


def test_verify_signature_uses_hmac_over_the_exact_raw_body() -> None:
    raw, signature = signed({"event_id": "evt-1"})
    verify_signature(raw, signature, SECRET)

    with pytest.raises(ValueError):
        verify_signature(raw + b" ", signature, SECRET)
    with pytest.raises(ValueError):
        verify_signature(raw, "sha256=" + "0" * 64, SECRET)
    with pytest.raises(ValueError):
        verify_signature(raw, signature, "")


def test_webhook_parser_accepts_only_allow_listed_statuses_and_fields() -> None:
    gateway = MockGateway()
    raw, _ = signed(
        {
            "event_id": "evt-1",
            "gateway_ref": "mock-1",
            "status": "paid",
            "occurred_at": NOW.isoformat(),
        }
    )
    event = gateway.parse_webhook(raw)

    assert event.event_id == "evt-1"
    assert event.status == "paid"
    assert len(event.payload_hash) == 64

    for status in ("captured", "authorised", "refund_settled"):
        bad, _ = signed(
            {
                "event_id": "evt-1",
                "gateway_ref": "mock-1",
                "status": status,
                "occurred_at": NOW.isoformat(),
            }
        )
        with pytest.raises(ValueError):
            gateway.parse_webhook(bad)


def test_schema_has_no_card_or_bank_data_fields() -> None:
    # Import the models so their tables are registered on the shared metadata.
    import re

    import travelos.core.models
    import travelos.payments.models  # noqa: F401

    forbidden = re.compile(r"\b(card|pan|cvv|cvc|bank_account|routing|iban)(_|$)")
    names = [
        column.name.lower() for table in Base.metadata.tables.values() for column in table.columns
    ]
    assert [name for name in names if forbidden.search(name)] == []
