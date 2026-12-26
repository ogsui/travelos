"""Unit tests for the deterministic failure-injection harness."""

from __future__ import annotations

import json
from pathlib import Path

from travelos.reliability import DEFAULT_OUTPUT, run_failure_injection
from travelos.reliability import main as reliability_main


def test_failure_injection_is_deterministic_and_handles_all_cases() -> None:
    first = run_failure_injection()
    assert first == run_failure_injection()
    assert first["version"] == 1
    assert first["passed"] is True
    assert first["handled"] == first["total"] > 0
    names = {case["name"] for case in first["cases"]}
    assert {
        "supplier_timeout",
        "supplier_sold_out",
        "supplier_partial_failure",
        "supplier_price_change",
        "oversized_payload",
        "clock_skew",
        "worker_crash_mid_booking",
        "duplicate_cancel_replay",
        "rate_limiter_exhaustion",
        "mixed_currency_money",
    } <= names
    assert all(case["handled"] for case in first["cases"])
    assert all(case["injected"] for case in first["cases"])


def test_reliability_check_writes_and_verifies_baseline(tmp_path: Path) -> None:
    target = tmp_path / "failure_injection.json"
    assert reliability_main(["--output", str(target)]) == 0
    assert json.loads(target.read_text(encoding="utf-8")) == run_failure_injection()
    assert reliability_main(["--check", "--output", str(target)]) == 0
    target.write_text("{}", encoding="utf-8")
    assert reliability_main(["--check", "--output", str(target)]) == 1
    assert DEFAULT_OUTPUT.name == "reliability_v1.json"
