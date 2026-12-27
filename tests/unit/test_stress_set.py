"""Unit tests for the synthetic 200+ inquiry stress set and locked holdout."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from travelos.inquiry.eval import load_gold, validate_gold_case
from travelos.inquiry.stress_set import (
    HOLDOUT_COUNT,
    STRESS_COUNT,
    build_stress_cases,
)
from travelos.inquiry.stress_set import main as stress_main


def test_stress_set_size_determinism_and_holdout() -> None:
    cases = build_stress_cases()
    assert len(cases) == STRESS_COUNT >= 200
    assert cases == build_stress_cases()
    holdout = [case for case in cases if case["holdout"]]
    assert len(holdout) == HOLDOUT_COUNT >= 50
    assert len({case["id"] for case in cases}) == STRESS_COUNT
    categories = {case["stress_category"] for case in cases}
    assert {"hinglish_mixed", "vague_dates", "changed_plans"} <= categories
    assert any(case["language"] == "hinglish" for case in cases)


def test_every_stress_case_passes_gold_validation() -> None:
    with __import__("tempfile").TemporaryDirectory() as directory:
        path = Path(directory) / "stress.jsonl"
        assert stress_main(["--output", str(path)]) == 0
        for case in load_gold(path):
            validate_gold_case(case)
        assert stress_main(["--check", "--output", str(path)]) == 0
        path.write_text("stale\n", encoding="utf-8")
        assert stress_main(["--check", "--output", str(path)]) == 1


def test_stress_cases_are_obviously_synthetic() -> None:
    text = json.dumps(build_stress_cases())
    assert "Synthetic" in text
    assert "@example.test" in text
    assert "+919000000001" in text
    assert "ENCRYPTION_KEY" not in text
    assert hashlib.sha256(text.encode("utf-8")).hexdigest()
