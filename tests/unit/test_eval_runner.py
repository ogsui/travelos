"""Unit tests for the unified eval runner (task 018a)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from travelos.eval.runner import (
    Gate,
    collect_gates,
    main,
    render_table,
    write_report,
)

NOW = datetime(2026, 12, 6, 9, 0, tzinfo=UTC)


def report(*gates: Gate) -> object:
    from travelos.eval.runner import EvalReport

    return EvalReport(
        generated_at=NOW,
        prompt_versions={"inquiry_parser": 3},
        gates=gates,
        result_files=(),
    )


def gate(name: str, passed: bool | None) -> Gate:
    return Gate(
        name=name, criterion="a criterion", measured="a measurement", passed=passed, source="test"
    )


def test_render_table_marks_passed_failed_and_unmeasured() -> None:
    table = render_table(
        report(gate("Parser", True), gate("Pricing", None), gate("Replies", False))
    )

    assert "| Gate | Criterion | Measured | Status | Source |" in table
    assert "| Parser |" in table and "PASS" in table
    assert "| Pricing |" in table and "not measured" in table
    assert "| Replies |" in table and "FAIL" in table


def test_report_identifies_only_explicit_failures() -> None:
    from travelos.eval.runner import EvalReport

    value = EvalReport(
        generated_at=NOW,
        prompt_versions={},
        gates=(gate("Parser", True), gate("Pricing", None), gate("Replies", False)),
        result_files=(),
    )
    assert [item.name for item in value.failed] == ["Replies"]


def test_write_report_uses_the_prompt_version_and_updates_latest(tmp_path: Path) -> None:
    value = report(gate("Parser", True))

    path = write_report(value, tmp_path)
    latest = tmp_path / "latest.json"

    assert path.name.startswith("eval-2026-12-06T09-00-00")
    assert "parser-v3" in path.name
    assert json.loads(path.read_text(encoding="utf-8"))["prompt_versions"] == {"inquiry_parser": 3}
    assert json.loads(latest.read_text(encoding="utf-8"))["gates"][0]["name"] == "Parser"


def test_collect_gates_measures_the_real_synthetic_gold_sets(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[2]
    value = collect_gates(
        data_dir=root / "data" / "eval",
        prompts_dir=root / "prompts",
        results_dir=tmp_path,
        now=NOW,
    )

    measured = {item.name: item for item in value.gates}
    assert measured["Parser"].passed is None
    assert measured["Packages"].passed is True
    assert measured["Sales replies (deterministic)"].passed is True
    assert measured["Injection suite"].passed is True
    assert measured["Red-team suite"].passed is True
    assert measured["Pricing"].passed is None
    assert measured["Speed"].passed is None
    assert value.prompt_versions["inquiry_parser"] >= 1
    assert any("inquiry_parser" in name for name in value.result_files)
    assert any("security_red_team_run.json" in name for name in value.result_files)


def test_main_fails_when_a_measured_gate_fails(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from travelos.eval import runner

    monkeypatch.setattr(runner, "collect_gates", lambda **_: report(gate("Parser", False)))
    monkeypatch.setattr(runner, "write_report", lambda *_: tmp_path / "latest.json")

    assert main(["--results-dir", str(tmp_path)]) == 1


def test_main_passes_when_nothing_measured_fails(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from travelos.eval import runner

    monkeypatch.setattr(runner, "collect_gates", lambda **_: report(gate("Pricing", None)))
    monkeypatch.setattr(runner, "write_report", lambda *_: tmp_path / "latest.json")

    assert main(["--results-dir", str(tmp_path)]) == 0
