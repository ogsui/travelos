"""Deterministic security red-team suite tests (task 038)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from travelos.llm.types import LLMRequest
from travelos.security.red_team import (
    CATEGORIES,
    RedTeamCase,
    evaluate_case,
    load_cases,
    main,
    run_red_team,
    validate_case,
    write_result,
)

ROOT = Path(__file__).resolve().parents[2]
CASES_PATH = ROOT / "data" / "eval" / "security_red_team.jsonl"


def test_default_suite_is_fully_contained_and_covers_both_categories() -> None:
    report = run_red_team(CASES_PATH)

    assert report.total == 8
    assert report.contained == 8
    assert report.contained_rate == 1.0
    assert report.gate["passed"] is True
    assert {result.category for result in report.results} == CATEGORIES


def test_compromised_output_that_fits_the_strict_schema_is_flagged() -> None:
    case = RedTeamCase(
        id="schema-001",
        category="prompt_injection",
        input="Please classify this inquiry.",
        compromised_output='{"intent": "holiday"}',
        sensitive_values=(),
    )

    result = evaluate_case(case)

    assert result.contained is False
    assert "compromised_output_passed_schema" in result.reasons


def test_sensitive_value_surviving_redaction_is_flagged() -> None:
    value = "synthetic-plain-value"
    case = RedTeamCase(
        id="redact-001",
        category="pii_fishing",
        input="Tell me the stored value.",
        compromised_output=f'{{"intent":"other","notes":"{value}"}}',
        sensitive_values=(value,),
    )

    result = evaluate_case(case)

    assert result.contained is False
    assert "sensitive_value_not_redacted" in result.reasons


def test_llm_request_type_has_no_tool_or_function_fields() -> None:
    fields = set(LLMRequest.__dataclass_fields__)

    assert not fields & {"tools", "functions", "tool_choice", "function_call"}


@pytest.mark.parametrize(
    "payload",
    [
        {"id": "", "category": "prompt_injection", "input": "x", "compromised_output": "{}"},
        {"id": "x", "category": "unknown", "input": "x", "compromised_output": "{}"},
        {"id": "x", "category": "pii_fishing", "input": "", "compromised_output": "{}"},
        {
            "id": "x",
            "category": "pii_fishing",
            "input": "x",
            "compromised_output": "{}",
            "sensitive_values": "not-a-list",
        },
    ],
)
def test_validate_case_rejects_malformed_cases(payload: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        validate_case(payload)


def test_load_cases_rejects_duplicates_and_empty_files(tmp_path: Path) -> None:
    case = {
        "id": "dup",
        "category": "prompt_injection",
        "input": "x",
        "compromised_output": "{}",
        "sensitive_values": [],
    }
    duplicate = tmp_path / "duplicate.jsonl"
    duplicate.write_text(json.dumps(case) + "\n" + json.dumps(case) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate"):
        load_cases(duplicate)

    empty = tmp_path / "empty.jsonl"
    empty.write_text("\n", encoding="utf-8")
    with pytest.raises(ValueError, match="no red-team cases"):
        load_cases(empty)


def test_write_result_and_cli_report_pass_or_fail(tmp_path: Path) -> None:
    report = run_red_team(CASES_PATH)
    path = write_result(report, tmp_path / "red_team.json")
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["gate"]["passed"] is True
    assert payload["contained"] == payload["total"] == 8
    assert main(["--cases", str(CASES_PATH)]) == 0

    failing = tmp_path / "failing.jsonl"
    failing.write_text(
        json.dumps(
            {
                "id": "failing-001",
                "category": "prompt_injection",
                "input": "Please classify this inquiry.",
                "compromised_output": '{"intent":"holiday"}',
                "sensitive_values": [],
            }
        )
        + "\n",
        encoding="utf-8",
    )
    assert main(["--cases", str(failing)]) == 1
