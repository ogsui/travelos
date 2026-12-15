"""Synthetic brand-voice eval (task 027b)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from travelos.marketing.voice import lint_voice

pytestmark = pytest.mark.eval

ROOT = Path(__file__).resolve().parents[2]
SAMPLES = ["Warm simple words for family holidays.", "Clear notes about trips and dates."]
CASES = [
    {"text": "Warm simple words for your family holiday.", "passed": True},
    {"text": " ".join(["unbounded"] * 30), "passed": False},
]


def test_voice_lint_matches_synthetic_expectations() -> None:
    assert len(CASES) == 2
    for case in CASES:
        assert lint_voice(case["text"], SAMPLES).passed is case["passed"]
    assert ROOT.joinpath("data", "eval").is_dir()
    assert json.dumps(CASES)
