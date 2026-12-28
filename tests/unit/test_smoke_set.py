"""Unit tests for the 240-case synthetic smoke set and corrected lakh multiplier."""

from __future__ import annotations

import hashlib
import json
import tempfile
from pathlib import Path

from travelos.inquiry.eval import load_gold, validate_gold_case
from travelos.inquiry.smoke_set import (
    LAKH_IN_PAISE,
    SMOKE_COUNT,
    build_smoke_cases,
)
from travelos.inquiry.smoke_set import main as smoke_main


def test_lakh_to_paise_multiplier_hand_written_expected_value() -> None:
    # 3 lakh INR = 300,000 rupees = 30,000,000 paise (exact integer arithmetic).
    assert LAKH_IN_PAISE == 10_000_000
    assert 3 * LAKH_IN_PAISE == 30_000_000

    cases = build_smoke_cases()
    three_lakh = [
        case
        for case in cases
        if case["gold_requirement"]["budget_paise"] == 30_000_000
        and "3 lakh" in case["evidence"].get("budget_paise", [])
    ]
    assert three_lakh


def test_smoke_set_size_determinism_and_no_holdout_claim() -> None:
    cases = build_smoke_cases()
    assert len(cases) == SMOKE_COUNT == 240
    assert cases == build_smoke_cases()
    assert all("holdout" not in case for case in cases)
    assert {case["category"] for case in cases} >= {
        "hinglish_mixed",
        "vague_dates",
        "changed_plans",
    }


def test_every_smoke_case_passes_gold_validation() -> None:
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "smoke.jsonl"
        assert smoke_main(["--output", str(path)]) == 0
        for case in load_gold(path):
            validate_gold_case(case)
        assert smoke_main(["--check", "--output", str(path)]) == 0
        path.write_text("stale\n", encoding="utf-8")
        assert smoke_main(["--check", "--output", str(path)]) == 1
        assert smoke_main(["--output", str(path)]) == 0
        assert json.loads(path.read_text(encoding="utf-8").splitlines()[0])["synthetic"] is True


def test_smoke_money_rules_v2_upper_bounds_and_per_person() -> None:
    cases = {case["id"]: case for case in build_smoke_cases()}
    range_case = cases["smoke_hinglish_mixed_001"]
    cap_case = cases["smoke_hinglish_mixed_002"]
    per_person_case = cases["smoke_hinglish_mixed_003"]

    assert range_case["gold_requirement"]["budget_paise"] == 2 * LAKH_IN_PAISE
    assert range_case["evidence"]["budget_paise"] == ["1-2 lakh tak"]
    assert cap_case["gold_requirement"]["budget_paise"] == 1 * LAKH_IN_PAISE
    assert cap_case["evidence"]["budget_paise"] == ["1 lakh max"]
    assert per_person_case["gold_requirement"]["budget_paise"] is None
    assert "budget_paise" in per_person_case["ambiguous_fields"]
    assert "budget_paise" not in per_person_case["evidence"]

    manifest = json.loads(
        Path("data/eval/results/smoke_set_manifest.json").read_text(encoding="utf-8")
    )
    assert manifest["rules_version"] == 2
    assert (
        manifest["file_sha256"]
        == hashlib.sha256(
            Path("data/eval/inquiry_smoke_240.jsonl").read_bytes().replace(b"\r\n", b"\n")
        ).hexdigest()
    )
