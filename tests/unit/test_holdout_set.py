"""Unit tests for the 60 hand-written holdout cases."""

from __future__ import annotations

import hashlib
import json
import tempfile
from pathlib import Path

from travelos.inquiry.eval import load_gold, validate_gold_case
from travelos.inquiry.holdout_set import HOLDOUT_COUNT, build_holdout
from travelos.inquiry.holdout_set import main as holdout_main


def test_holdout_is_sixty_hand_written_cases_with_required_phrases() -> None:
    cases = build_holdout()
    assert len(cases) == HOLDOUT_COUNT == 60
    assert cases == build_holdout()
    assert all(case["holdout"] is True for case in cases)
    assert all(case["human_validated"] is False for case in cases)

    joined = json.dumps(cases, ensure_ascii=False)
    for phrase in ("Diwali ke aas paas", "hum dono aur mummy papa", "2-2.5 lakh tak"):
        assert phrase in joined
    assert any("\n" in case["message"] for case in cases)  # multi-message corrections
    assert len({case["id"] for case in cases}) == 60


def test_holdout_gold_validation_and_cli_check() -> None:
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "holdout.jsonl"
        assert holdout_main(["--output", str(path)]) == 0
        for case in load_gold(path):
            validate_gold_case(case)
        assert holdout_main(["--check", "--output", str(path)]) == 0
        path.write_text("stale\n", encoding="utf-8")
        assert holdout_main(["--check", "--output", str(path)]) == 1


def test_holdout_money_rules_v2_upper_bounds_and_per_person() -> None:
    by_id = {case["id"]: case for case in build_holdout()}
    expected_upper_bounds = {
        "holdout_003": 25_000_000,
        "holdout_010": 25_000_000,
        "holdout_014": 30_000_000,
        "holdout_027": 25_000_000,
        "holdout_030": 30_000_000,
        "holdout_031": 25_000_000,
        "holdout_032": 15_000_000,
        "holdout_033": 40_000_000,
        "holdout_044": 25_000_000,
        "holdout_051": 25_000_000,
        "holdout_055": 25_000_000,
    }
    for case_id, expected in expected_upper_bounds.items():
        case = by_id[case_id]
        assert case["gold_requirement"]["budget_paise"] == expected
        assert "budget_paise" in case["evidence"]
        assert "budget_paise" not in case["ambiguous_fields"]

    for case_id in ("holdout_024", "holdout_034"):
        case = by_id[case_id]
        assert case["gold_requirement"]["budget_paise"] is None
        assert "budget_paise" in case["ambiguous_fields"]


def test_holdout_044_has_no_stray_chinese_characters() -> None:
    case = next(item for item in build_holdout() if item["id"] == "holdout_044")
    assert "通话" not in case["message"]
    assert "call" in case["message"]


def test_holdout_manifest_is_refrozen_v2_without_human_validation() -> None:
    manifest = json.loads(
        Path("data/eval/results/holdout_manifest.json").read_text(encoding="utf-8")
    )
    assert manifest["frozen"] is True
    assert manifest["rules_version"] == 2
    assert manifest["human_validated"] is False
    assert manifest["independent_authorship"] is False
    assert (
        manifest["file_sha256"]
        == hashlib.sha256(
            Path("data/eval/inquiry_holdout_60.jsonl").read_bytes().replace(b"\r\n", b"\n")
        ).hexdigest()
    )
