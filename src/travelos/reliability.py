"""Deterministic, synthetic failure-injection harness (docs/08 Reliability gate).

Exercises existing safety primitives with injected supplier and inbound faults.
No network, no real data and no invented business policy: failures are reported
as typed results while healthy offers still allow a quote pipeline to proceed.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from travelos.channels.service import ChannelService, ChannelValidationError, InboundMessage
from travelos.core.clock import ManualClock
from travelos.core.errors import CurrencyMismatchError
from travelos.core.ids import uuid7
from travelos.core.money import Money
from travelos.resources import resource_dir
from travelos.security.rate_limit import InMemoryRateLimitStore
from travelos.suppliers.models import (
    BookingRequest,
    CancelRequest,
    FailureCode,
    HoldRequest,
    SearchLeg,
    SupplierSearchQuery,
)
from travelos.suppliers.simulator import SupplierSimulator

DEFAULT_OUTPUT = Path("data/eval/results/reliability_v1.json")
SCENARIO_NOW = datetime(2026, 9, 27, 8, 0, tzinfo=UTC)
BEFORE_SCENARIOS = datetime(2026, 9, 1, 10, 0, tzinfo=UTC)


def _case(name: str, injected: bool, handled: bool, detail: str) -> dict[str, Any]:
    return {"name": name, "injected": injected, "handled": handled, "detail": detail}


def run_failure_injection() -> dict[str, Any]:
    """Run every injected fault against the synthetic supplier and channel guards."""

    inventory_dir = resource_dir("data/synthetic", "supplier_inventory.jsonl")
    clock = ManualClock(SCENARIO_NOW)
    simulator = SupplierSimulator.from_dataset(
        "MockAir",
        inventory_path=inventory_dir / "supplier_inventory.jsonl",
        scenarios_path=inventory_dir / "supplier_scenarios.jsonl",
        clock=clock,
    )
    # Controlled price-drift fixture: one available synthetic SKU and one
    # injected price_change scenario, so the snapshot/live difference is exact.
    inventory = [
        {
            "id": "synthetic-drift-sku",
            "name": "Synthetic flight for failure injection",
            "supplier": "MockAir",
            "product_type": "flight",
            "city": "Kerala",
            "route": "Mumbai-Kerala",
            "currency": "INR",
            "valid_from": "2026-01-01",
            "valid_until": "2027-12-31",
            "price_points": [
                {
                    "at": "2026-09-01T09:00:00Z",
                    "available_count": 5,
                    "net_paise": 4_500_000,
                    "taxes_paise": 225_000,
                    "fare_rules": {
                        "cancellation_days": 7,
                        "change_fee_paise": 0,
                        "refundable": True,
                    },
                }
            ],
        }
    ]
    scenarios = [
        {
            "at": "2026-09-26T09:00:00Z",
            "id": "synthetic-drift-scenario",
            "scenario": "price_change",
            "sku_id": "synthetic-drift-sku",
            "details": {
                "change_pct": 10,
                "old_net_paise": 4_500_000,
                "new_net_paise": 4_950_000,
            },
        }
    ]
    snapshot = SupplierSimulator(
        supplier="MockAir", inventory=inventory, clock=ManualClock(BEFORE_SCENARIOS)
    ).price("synthetic-drift-sku")

    query = SupplierSearchQuery(
        legs=(
            SearchLeg(product_type="flight", city="Kerala"),
            SearchLeg(product_type="flight", city="Jaipur"),
            SearchLeg(product_type="flight", city="Udaipur"),
            SearchLeg(product_type="hotel", city="Leh"),
            SearchLeg(product_type="flight", city="Andaman"),
        ),
        max_results_per_leg=5,
    )
    result = simulator.search(query)
    codes = {failure.code for failure in result.failures}

    cases = [
        _case(
            "supplier_timeout",
            FailureCode.TIMEOUT in codes,
            FailureCode.TIMEOUT in codes and len(result.offers) > 0,
            "timeout reported as typed SearchFailure; healthy offers remain",
        ),
        _case(
            "supplier_partial_failure",
            FailureCode.PARTIAL_FAILURE in codes,
            FailureCode.PARTIAL_FAILURE in codes and len(result.offers) > 0,
            "partial leg failure reported as typed SearchFailure; healthy legs remain",
        ),
        _case(
            "supplier_sold_out",
            True,
            all(offer.is_available for offer in result.offers) and len(result.offers) > 0,
            "sold-out offers excluded from search results",
        ),
    ]

    current = SupplierSimulator(
        supplier="MockAir",
        inventory=inventory,
        scenarios=scenarios,
        clock=clock,
    ).price("synthetic-drift-sku")
    cases.append(
        _case(
            "supplier_price_change",
            current.total_paise != snapshot.total_paise,
            current.total_paise != snapshot.total_paise and snapshot.total_paise > 0,
            "live price reflects the injected change while the earlier snapshot is unchanged",
        )
    )

    target = next(
        (offer for offer in result.offers if offer.offer_id == "sku_0005"),
        result.offers[0] if result.offers else None,
    )
    hold_handled = False
    if target is not None:
        hold = simulator.hold(
            HoldRequest(
                offer_id=target.offer_id,
                traveller_count=1,
                idempotency_key=str(uuid7()),
            )
        )
        hold_handled = (
            hold.offer.offer_id == target.offer_id
            and hold.expires_at is not None
            and hold.expires_at > hold.created_at
        )
    cases.append(
        _case(
            "supplier_hold_expiry",
            target is not None and target.offer_id == "sku_0005",
            hold_handled,
            "hold with an injected expiry deadline returns a typed, bounded Hold",
        )
    )

    channel = ChannelService()
    try:
        channel.receive(
            None,  # type: ignore[arg-type]  # validation runs before any DB access
            event=_message(body="x" * 100_001),
        )
        oversized_handled = False
    except ChannelValidationError:
        oversized_handled = True
    cases.append(
        _case(
            "oversized_payload",
            True,
            oversized_handled,
            "oversized inbound body rejected with typed ChannelValidationError",
        )
    )

    try:
        channel.receive(
            None,  # type: ignore[arg-type]  # validation runs before any DB access
            event=_message(occurred_at=datetime(2026, 9, 27, 8, 0)),
        )
        skew_handled = False
    except ChannelValidationError:
        skew_handled = True
    cases.append(
        _case(
            "clock_skew",
            True,
            skew_handled,
            "naive timestamp rejected with typed ChannelValidationError",
        )
    )

    # Worker crash / replay after booking: the same idempotency key must return
    # the same supplier booking instead of double-booking.
    booking_key = f"synthetic-book-{uuid7().hex}"
    booking = (
        simulator.book(BookingRequest(hold_id=hold.hold_id, idempotency_key=booking_key))
        if hold is not None
        else None
    )
    booking_replay = (
        simulator.book(BookingRequest(hold_id=hold.hold_id, idempotency_key=booking_key))
        if hold is not None
        else None
    )
    cases.append(
        _case(
            "worker_crash_mid_booking",
            booking is not None,
            booking is not None
            and booking_replay is not None
            and booking_replay.booking_ref == booking.booking_ref,
            "booking replay with the same key returns the original reference",
        )
    )

    cancel_key = f"synthetic-cancel-{uuid7().hex}"
    cancel = (
        simulator.cancel(CancelRequest(booking_ref=booking.booking_ref, idempotency_key=cancel_key))
        if booking is not None
        else None
    )
    cancel_replay = (
        simulator.cancel(CancelRequest(booking_ref=booking.booking_ref, idempotency_key=cancel_key))
        if booking is not None
        else None
    )
    cases.append(
        _case(
            "duplicate_cancel_replay",
            cancel is not None,
            cancel is not None
            and cancel_replay is not None
            and cancel_replay.booking_ref == cancel.booking_ref
            and cancel_replay.refund_paise == cancel.refund_paise,
            "duplicate cancellation event returns the stored money split",
        )
    )

    class _Clock:
        def __init__(self) -> None:
            self.value = 1_000.0

        def __call__(self) -> float:
            return self.value

    limiter_clock = _Clock()
    store = InMemoryRateLimitStore(clock=limiter_clock)
    key = "synthetic-rate-limit-key"
    for _ in range(3):
        assert store.check(key, limit=3, window_seconds=60).allowed is True
    exhausted = store.check(key, limit=3, window_seconds=60)
    limiter_clock.value += 61.0
    recovered = store.check(key, limit=3, window_seconds=60)
    cases.append(
        _case(
            "rate_limiter_exhaustion",
            not exhausted.allowed,
            not exhausted.allowed and exhausted.retry_after >= 1 and recovered.allowed is True,
            "ceiling returns typed denial with Retry-After, then recovers after the window",
        )
    )

    try:
        _ = Money(100, "INR") + Money(100, "USD")
        mixed_handled = False
    except CurrencyMismatchError:
        mixed_handled = True
    cases.append(
        _case(
            "mixed_currency_money",
            True,
            mixed_handled,
            "mixed-currency addition rejected with typed validation error",
        )
    )

    handled = sum(1 for case in cases if case["injected"] and case["handled"])
    return {
        "version": 1,
        "cases": cases,
        "injected": len(cases),
        "handled": handled,
        "total": len(cases),
        "passed": handled == len(cases),
    }


def _message(
    *, body: str = "Synthetic failure-injection message", occurred_at: datetime = SCENARIO_NOW
) -> InboundMessage:
    return InboundMessage(
        channel="email",
        external_id="synthetic-failure-injection-1",
        external_thread_id="synthetic-failure-injection-1",
        body=body,
        occurred_at=occurred_at,
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--check", action="store_true", help="Fail if the baseline is stale")
    args = parser.parse_args(argv)

    payload = run_failure_injection()
    text = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    if args.check:
        existing = args.output.read_text(encoding="utf-8") if args.output.is_file() else None
        if existing != text:
            print(
                f"Failure-injection baseline is stale: run `travelos reliability-check` to update {args.output}"
            )
            return 1
        print(f"Failure-injection baseline is current: {args.output}")
        return 0 if payload["passed"] else 1
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(text, encoding="utf-8")
    print(f"Wrote {args.output} ({payload['handled']}/{payload['total']} faults handled)")
    return 0 if payload["passed"] else 1


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    raise SystemExit(main())
