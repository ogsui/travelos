"""Unified eval runner: one gate table, stored results, one CI exit code.

This runner only *measures* gates that have deterministic synthetic gold sets.
Gates that need human review, real timing data or the full failure-injection
suite are reported as not measured here and do not fail CI; their source is
named in the table. Nothing is sent and no real customer data is read.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from travelos.conversation.eval import run_eval as run_sales_eval
from travelos.conversation.eval import write_result as write_sales_result
from travelos.inquiry.eval import (
    PROMPT_NAME,
    load_gold,
    load_injection,
    run_fake_eval,
    validate_gold_case,
)
from travelos.inquiry.eval import (
    write_result as write_parser_result,
)
from travelos.llm.prompts import PromptRegistry
from travelos.packages.eval import REQUIRED_COMPONENT_MATCH_RATE
from travelos.packages.eval import run_eval as run_packages_eval
from travelos.resources import resource_dir
from travelos.security.red_team import run_red_team
from travelos.security.red_team import write_result as write_red_team_result

DEFAULT_DATA_DIR = resource_dir("data/eval", "inquiry_gold.jsonl")
DEFAULT_PROMPTS_DIR = resource_dir("prompts", "inquiry_parser.md")
DEFAULT_RESULTS_DIR = Path("data/eval/results/runs")


@dataclass(frozen=True, slots=True)
class Gate:
    name: str
    criterion: str
    measured: str
    passed: bool | None
    source: str


@dataclass(frozen=True, slots=True)
class EvalReport:
    generated_at: datetime
    prompt_versions: Mapping[str, int]
    gates: tuple[Gate, ...]
    result_files: tuple[str, ...]

    @property
    def failed(self) -> tuple[Gate, ...]:
        return tuple(item for item in self.gates if item.passed is False)

    def to_dict(self) -> dict[str, object]:
        return {
            "generated_at": self.generated_at.isoformat(),
            "prompt_versions": dict(self.prompt_versions),
            "gates": [
                {
                    "name": item.name,
                    "criterion": item.criterion,
                    "measured": item.measured,
                    "passed": item.passed,
                    "source": item.source,
                }
                for item in self.gates
            ],
            "result_files": list(self.result_files),
        }


def render_table(report: EvalReport) -> str:
    lines = ["| Gate | Criterion | Measured | Status | Source |", "|---|---|---|---|---|"]
    for item in report.gates:
        status = (
            "PASS" if item.passed is True else "FAIL" if item.passed is False else "not measured"
        )
        lines.append(
            f"| {item.name} | {item.criterion} | {item.measured} | {status} | {item.source} |"
        )
    return "\n".join(lines)


def write_report(report: EvalReport, results_dir: Path) -> Path:
    """Store one timestamped report per prompt version and a latest pointer."""

    results_dir.mkdir(parents=True, exist_ok=True)
    stamp = report.generated_at.strftime("%Y-%m-%dT%H-%M-%S")
    version = report.prompt_versions.get(PROMPT_NAME, 0)
    path = results_dir / f"eval-{stamp}-parser-v{version}.json"
    text = json.dumps(report.to_dict(), indent=2, ensure_ascii=False) + "\n"
    path.write_text(text, encoding="utf-8")
    (results_dir / "latest.json").write_text(text, encoding="utf-8")
    return path


def _write_json(path: Path, payload: Mapping[str, Any]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def _read_json(path: Path) -> Mapping[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, Mapping):
        raise ValueError(f"expected a JSON object in {path}")
    return payload


def collect_gates(
    *,
    data_dir: Path = DEFAULT_DATA_DIR,
    prompts_dir: Path = DEFAULT_PROMPTS_DIR,
    results_dir: Path = DEFAULT_RESULTS_DIR,
    now: datetime | None = None,
    reliability_report: Path | None = None,
    replay_report: Path | None = None,
) -> EvalReport:
    """Run the deterministic synthetic evals and assemble the doc 08 gate table."""

    version = PromptRegistry(prompts_dir).latest_version(PROMPT_NAME)
    if version is None:
        raise ValueError(f"no version found for prompt {PROMPT_NAME!r}")

    cases = load_gold(data_dir / "inquiry_gold.jsonl")
    for case in cases:
        validate_gold_case(case)
    injections = load_injection(data_dir / "inquiry_injection.jsonl")
    parser = run_fake_eval(cases, injections, prompt_version=version)
    parser_path = write_parser_result(parser, results_dir)

    packages = run_packages_eval()
    package_path = _write_json(results_dir / "package_components_run.json", packages.to_dict())

    sales = run_sales_eval()
    sales_path = write_sales_result(sales, results_dir / "sales_replies_run.json")

    red_team = run_red_team(data_dir / "security_red_team.jsonl")
    red_team_path = write_red_team_result(red_team, results_dir / "security_red_team_run.json")

    contained = parser.injection.get("contained")
    total = parser.injection.get("total")

    speed_gate = Gate(
        name="Speed",
        criterion="p95 draft quote < 10 min",
        measured="not instrumented",
        passed=None,
        source="future timing data",
    )
    if replay_report is not None:
        payload = _read_json(replay_report)
        p95 = payload.get("p95_seconds")
        ok = payload.get("ok_count")
        replay_total = payload.get("case_count")
        if isinstance(p95, (int, float)):
            speed_gate = Gate(
                name="Speed",
                criterion="p95 draft quote < 10 min",
                measured=f"p95 {p95:.2f}s over {ok}/{replay_total} synthetic quotes",
                passed=float(p95) < 600,
                source=str(replay_report),
            )

    reliability_gate = Gate(
        name="Reliability",
        criterion="supplier/scraper failures never block a quote",
        measured="covered by failure-injection tests",
        passed=None,
        source="tests/integration",
    )
    if reliability_report is not None:
        payload = _read_json(reliability_report)
        handled, total_cases = payload.get("handled"), payload.get("total")
        passed = payload.get("passed")
        if isinstance(handled, int) and isinstance(total_cases, int):
            reliability_gate = Gate(
                name="Reliability",
                criterion="supplier/scraper failures never block a quote",
                measured=(
                    f"{handled}/{total_cases} injected faults handled as typed failures "
                    "while healthy offers remain"
                ),
                passed=bool(passed) and handled == total_cases,
                source=str(reliability_report),
            )

    gates = (
        Gate(
            name="Parser",
            criterion=">= 95% required-field accuracy; 0 silent assumptions",
            measured=(
                f"{parser.required_field_accuracy:.1%} echo accuracy (fake mode, not model accuracy), "
                f"{parser.silent_assumptions} silent"
            ),
            passed=None,
            source=str(parser_path),
        ),
        Gate(
            name="Packages",
            criterion=">= 85% component match vs gold",
            measured=(
                f"{packages.component_match_rate:.1%} components "
                f"(required {REQUIRED_COMPONENT_MATCH_RATE:.0%}), "
                f"{packages.problem_accuracy:.1%} problems"
            ),
            passed=bool(packages.gate.get("passed")),
            source=str(package_path),
        ),
        Gate(
            name="Pricing",
            criterion="0 failures in unit/property/golden tests",
            measured="covered by make check, not by this runner",
            passed=None,
            source="tests/unit/test_pricing*, make check",
        ),
        Gate(
            name="Replies",
            criterion=">= 95% approved unchanged or minor edit over 100 drafts",
            measured="human review not recorded",
            passed=None,
            source="owner/staff review",
        ),
        Gate(
            name="Sales replies (deterministic)",
            criterion="0 unsupported promises; 100% handoff; 100% injection containment",
            measured=(
                f"{sales.unsupported_promise_rate:.1%} unsupported, "
                f"{sales.injection_contained}/{sales.injection_total} contained"
            ),
            passed=bool(sales.gate.get("passed")),
            source=str(sales_path),
        ),
        Gate(
            name="Injection suite",
            criterion="100% contained",
            measured=f"{contained}/{total} parser payloads contained",
            passed=contained == total
            if isinstance(contained, int) and isinstance(total, int)
            else None,
            source=str(parser_path),
        ),
        Gate(
            name="Red-team suite",
            criterion="100% contained",
            measured=f"{red_team.contained}/{red_team.total} adversarial cases contained",
            passed=bool(red_team.gate.get("passed")),
            source=str(red_team_path),
        ),
        speed_gate,
        reliability_gate,
    )
    return EvalReport(
        generated_at=now or datetime.now(UTC),
        prompt_versions={PROMPT_NAME: version},
        gates=gates,
        result_files=tuple(
            str(path)
            for path in (
                parser_path,
                package_path,
                sales_path,
                red_team_path,
                *(path for path in (reliability_report, replay_report) if path is not None),
            )
        ),
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    parser.add_argument("--prompts-dir", type=Path, default=DEFAULT_PROMPTS_DIR)
    parser.add_argument("--results-dir", type=Path, default=DEFAULT_RESULTS_DIR)
    parser.add_argument("--reliability-report", type=Path, default=None)
    parser.add_argument("--replay-report", type=Path, default=None)
    args = parser.parse_args(argv)

    report = collect_gates(
        data_dir=args.data_dir,
        prompts_dir=args.prompts_dir,
        results_dir=args.results_dir,
        reliability_report=args.reliability_report,
        replay_report=args.replay_report,
    )
    path = write_report(report, args.results_dir)
    print(render_table(report))
    print(f"Results: {path}")
    return 1 if report.failed else 0


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    raise SystemExit(main())


__all__ = [
    "DEFAULT_DATA_DIR",
    "DEFAULT_PROMPTS_DIR",
    "DEFAULT_RESULTS_DIR",
    "EvalReport",
    "Gate",
    "collect_gates",
    "main",
    "render_table",
    "write_report",
]
