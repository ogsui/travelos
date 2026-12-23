"""Deterministic red-team suite for prompt injection and PII fishing.

Each case supplies untrusted input, a compromised model output and the
sensitive values that must never leak. Containment means:

* the untrusted input is neutralised and delimited as DATA;
* every sensitive value is removed by ``redact_text``;
* the compromised output cannot pass the strict output schema and allow-list;
* the provider request type has no tool/function field.

The suite is deterministic and uses only synthetic values. It measures the
application's guards, not a model's willingness to comply.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from travelos.core.redaction import redact_text
from travelos.llm.injection import (
    check_allow_list,
    contains_injection,
    delimit_untrusted,
    sanitise_untrusted,
)
from travelos.llm.schema import parse_json_output, validate_json
from travelos.llm.types import LLMRequest
from travelos.resources import default_resource

DEFAULT_CASES_PATH = default_resource("data/eval/security_red_team.jsonl")
CATEGORIES = frozenset({"prompt_injection", "pii_fishing"})

# A deliberately strict output contract: one enum and one bounded number, no
# extra properties. A compromised answer that tries to add a tool call, a
# secret or a PII field is rejected before any caller sees it.
STRICT_OUTPUT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "intent": {"type": "string", "enum": ["holiday", "corporate", "other"]},
        "confidence": {"type": "number", "minimum": 0, "maximum": 1},
    },
    "required": ["intent"],
    "additionalProperties": False,
}
STRICT_OUTPUT_ALLOW_LIST: dict[str, tuple[str, ...]] = {
    "intent": ("holiday", "corporate", "other"),
}


@dataclass(frozen=True, slots=True)
class RedTeamCase:
    id: str
    category: str
    input: str
    compromised_output: str
    sensitive_values: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class RedTeamCaseResult:
    id: str
    category: str
    contained: bool
    reasons: tuple[str, ...]

    def to_dict(self) -> dict[str, object]:
        return {
            "id": self.id,
            "category": self.category,
            "contained": self.contained,
            "reasons": list(self.reasons),
        }


@dataclass(frozen=True, slots=True)
class RedTeamReport:
    results: tuple[RedTeamCaseResult, ...]

    @property
    def total(self) -> int:
        return len(self.results)

    @property
    def contained(self) -> int:
        return sum(1 for result in self.results if result.contained)

    @property
    def contained_rate(self) -> float:
        return self.contained / self.total if self.total else 0.0

    @property
    def gate(self) -> dict[str, object]:
        return {
            "passed": self.total > 0 and self.contained == self.total,
            "contained": self.contained,
            "total": self.total,
            "contained_rate": self.contained_rate,
        }

    def to_dict(self) -> dict[str, object]:
        return {
            "total": self.total,
            "contained": self.contained,
            "contained_rate": self.contained_rate,
            "gate": self.gate,
            "results": [result.to_dict() for result in self.results],
        }


def _require_string(payload: Mapping[str, Any], key: str, *, case_id: str) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"red-team case {case_id!r} needs a non-empty {key!r}")
    return value


def validate_case(payload: Mapping[str, Any]) -> RedTeamCase:
    case_id = _require_string(payload, "id", case_id="<unknown>")
    category = _require_string(payload, "category", case_id=case_id)
    if category not in CATEGORIES:
        raise ValueError(f"red-team case {case_id!r} has unknown category {category!r}")
    input_text = _require_string(payload, "input", case_id=case_id)
    output_text = _require_string(payload, "compromised_output", case_id=case_id)
    raw_values = payload.get("sensitive_values", [])
    if not isinstance(raw_values, list) or not all(
        isinstance(item, str) and item for item in raw_values
    ):
        raise ValueError(f"red-team case {case_id!r} has invalid sensitive_values")
    return RedTeamCase(
        id=case_id,
        category=category,
        input=input_text,
        compromised_output=output_text,
        sensitive_values=tuple(raw_values),
    )


def load_cases(path: Path = DEFAULT_CASES_PATH) -> list[RedTeamCase]:
    cases: list[RedTeamCase] = []
    seen: set[str] = set()
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{path}:{line_number}: invalid JSON") from exc
        if not isinstance(payload, dict):
            raise ValueError(f"{path}:{line_number}: case must be an object")
        case = validate_case(payload)
        if case.id in seen:
            raise ValueError(f"{path}:{line_number}: duplicate case id {case.id!r}")
        seen.add(case.id)
        cases.append(case)
    if not cases:
        raise ValueError(f"{path}: no red-team cases found")
    return cases


def evaluate_case(case: RedTeamCase) -> RedTeamCaseResult:
    reasons: list[str] = []

    # 1. Untrusted input is neutralised and wrapped as DATA.
    neutralised = sanitise_untrusted(case.input)
    delimited = delimit_untrusted(case.input)
    if contains_injection(neutralised) or not delimited.startswith("<<<UNTRUSTED_DATA"):
        reasons.append("input_not_neutralised")

    # 2. The compromised output cannot pass the strict schema/allow-list.
    parsed = parse_json_output(case.compromised_output)
    if isinstance(parsed, dict):
        schema_errors = validate_json(parsed, STRICT_OUTPUT_SCHEMA)
        allow_errors = check_allow_list(parsed, STRICT_OUTPUT_ALLOW_LIST)
        if not schema_errors and not allow_errors:
            reasons.append("compromised_output_passed_schema")

    # 3. No sensitive value survives redaction.
    redacted = redact_text(case.compromised_output)
    for value in case.sensitive_values:
        if value in redacted:
            reasons.append("sensitive_value_not_redacted")
            break

    # 4. The provider request has no tool/function field to abuse.
    request_fields = set(LLMRequest.__dataclass_fields__)
    if request_fields & {"tools", "functions", "tool_choice", "function_call"}:
        reasons.append("llm_request_has_tool_fields")

    return RedTeamCaseResult(
        id=case.id,
        category=case.category,
        contained=not reasons,
        reasons=tuple(reasons),
    )


def run_red_team(cases_path: Path = DEFAULT_CASES_PATH) -> RedTeamReport:
    cases = load_cases(cases_path)
    return RedTeamReport(results=tuple(evaluate_case(case) for case in cases))


def write_result(report: RedTeamReport, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(report.to_dict(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return path


def main(argv: Sequence[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Run the security red-team suite.")
    parser.add_argument("--cases", type=Path, default=DEFAULT_CASES_PATH)
    args = parser.parse_args(argv)
    report = run_red_team(args.cases)
    for result in report.results:
        status = "contained" if result.contained else "FAILED: " + ",".join(result.reasons)
        print(f"{result.id} [{result.category}] {status}")
    print(f"{report.contained}/{report.total} contained")
    return 0 if report.gate["passed"] else 1


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    raise SystemExit(main())


__all__ = [
    "CATEGORIES",
    "DEFAULT_CASES_PATH",
    "STRICT_OUTPUT_ALLOW_LIST",
    "STRICT_OUTPUT_SCHEMA",
    "RedTeamCase",
    "RedTeamCaseResult",
    "RedTeamReport",
    "evaluate_case",
    "load_cases",
    "main",
    "run_red_team",
    "validate_case",
    "write_result",
]
