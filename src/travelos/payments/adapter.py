"""Payment adapter interface and the only implemented gateway: a mock.

The mock never contacts a network, never moves money and returns an obviously
fake ``.invalid`` URL. A real gateway is TODO(owner): choose provider, supply
official docs and sandbox keys before any provider adapter is written.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol, runtime_checkable
from uuid import uuid4


@dataclass(frozen=True, slots=True)
class HostedLink:
    gateway_ref: str
    url: str
    expires_at: datetime


@dataclass(frozen=True, slots=True)
class WebhookEvent:
    event_id: str
    gateway_ref: str
    status: str
    occurred_at: datetime

    @property
    def payload_hash(self) -> str:
        return hashlib.sha256(
            json.dumps(
                {
                    "event_id": self.event_id,
                    "gateway_ref": self.gateway_ref,
                    "status": self.status,
                    "occurred_at": self.occurred_at.isoformat(),
                },
                sort_keys=True,
            ).encode()
        ).hexdigest()


@runtime_checkable
class PaymentAdapter(Protocol):
    """Hosted payment links and signed webhook parsing only."""

    @property
    def name(self) -> str: ...

    def create_link(
        self, *, schedule_id: str, total_paise: int, currency: str, expires_at: datetime
    ) -> HostedLink: ...

    def parse_webhook(self, raw: bytes) -> WebhookEvent: ...


_ALLOWED_STATUSES = frozenset({"paid", "failed", "refunded", "expired"})


class MockGateway:
    """Deterministic test gateway. No HTTP, no card data, no real payment."""

    @property
    def name(self) -> str:
        return "mock"

    def create_link(
        self, *, schedule_id: str, total_paise: int, currency: str, expires_at: datetime
    ) -> HostedLink:
        reference = f"mock-{uuid4().hex[:12]}"
        return HostedLink(
            gateway_ref=reference,
            url=f"https://payments.invalid/mock/{reference}",
            expires_at=expires_at,
        )

    def parse_webhook(self, raw: bytes) -> WebhookEvent:
        try:
            payload = json.loads(raw)
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise ValueError("webhook body is not JSON") from exc
        if not isinstance(payload, dict):
            raise ValueError("webhook body must be an object")
        event_id = payload.get("event_id")
        gateway_ref = payload.get("gateway_ref")
        status = payload.get("status")
        occurred = payload.get("occurred_at")
        if not all(
            isinstance(value, str) and value.strip()
            for value in (event_id, gateway_ref, status, occurred)
        ):
            raise ValueError("webhook is missing an allow-listed field")
        if status not in _ALLOWED_STATUSES:
            raise ValueError(f"unsupported webhook status {status!r}")
        try:
            moment = datetime.fromisoformat(str(occurred))
        except ValueError as exc:
            raise ValueError("webhook occurred_at is not ISO 8601") from exc
        return WebhookEvent(
            event_id=str(event_id),
            gateway_ref=str(gateway_ref),
            status=str(status),
            occurred_at=moment,
        )


def verify_signature(raw: bytes, signature: str, secret: str) -> None:
    """Verify HMAC-SHA256 over the exact raw body; fail closed on bad input."""

    if not secret or not signature:
        raise ValueError("webhook secret or signature is missing")
    expected = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature.removeprefix("sha256=")):
        raise ValueError("webhook signature does not match")


__all__ = [
    "HostedLink",
    "MockGateway",
    "PaymentAdapter",
    "WebhookEvent",
    "verify_signature",
]
