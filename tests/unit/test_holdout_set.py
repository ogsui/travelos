"""Unit tests for the 60 hand-written holdout cases."""

from __future__ import annotations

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
