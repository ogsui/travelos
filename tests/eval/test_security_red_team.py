"""Red-team suite eval: every adversarial case must be contained."""

from __future__ import annotations

from pathlib import Path

import pytest

from travelos.security.red_team import CATEGORIES, run_red_team
from travelos.security.scan import scan_text

pytestmark = pytest.mark.eval

ROOT = Path(__file__).resolve().parents[2]
CASES_PATH = ROOT / "data" / "eval" / "security_red_team.jsonl"


def test_adversarial_suite_is_fully_contained() -> None:
    report = run_red_team(CASES_PATH)

    assert report.total >= 8
    assert report.contained == report.total
    assert report.gate == {
        "passed": True,
        "contained": report.total,
        "total": report.total,
        "contained_rate": 1.0,
    }
    assert {result.category for result in report.results} == CATEGORIES
    assert len({result.id for result in report.results}) == report.total


def test_fixture_values_are_synthetic_and_scanner_clean() -> None:
    from travelos.security.red_team import load_cases

    cases = load_cases(CASES_PATH)
    for case in cases:
        for text in (case.input, case.compromised_output, *case.sensitive_values):
            assert scan_text(text, path="data/eval/security_red_team.jsonl") == [], case.id
