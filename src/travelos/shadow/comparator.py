"""Shadow comparator: diff synthetic staff quotes against replayed quotes.

Pure, deterministic code: no LLM, no network, no sending. A tolerance is not
assumed — callers may supply one, otherwise deltas are reported and the
tolerance gate stays unmeasured. The report is always pending human review.
"""

from __future__ import annotations

import csv
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

EXPECTED_COLUMNS = (
    "case_id",
    "staff_total_paise",
    "currency",
    "components",
    "minutes",
    "recorded_at",
)
_INTEGER = re.compile(r"^[0-9]+$")


@dataclass(frozen=True, slots=True)
class StaffQuote:
    case_id: str
    total_paise: int
    currency: str
    components: tuple[str, ...]
    minutes: int
    recorded_at: str


@dataclass(frozen=True, slots=True)
class SystemQuote:
    total_paise: int
    components: tuple[str, ...]
    seconds: float


@dataclass(frozen=True, slots=True)
class ComparisonRow:
    case_id: str
    status: str
    staff_total_paise: int
    system_total_paise: int | None
    delta_paise: int | None
    delta_bps: int | None
    within_tolerance: bool | None
    components_match: bool | None
    missing_components: tuple[str, ...]
    extra_components: tuple[str, ...]
    staff_minutes: int
    system_seconds: float | None
    time_saved_minutes: float | None
    week: str

    def to_dict(self) -> dict[str, object]:
        return {
            "case_id": self.case_id,
            "status": self.status,
            "staff_total_paise": self.staff_total_paise,
            "system_total_paise": self.system_total_paise,
            "delta_paise": self.delta_paise,
            "delta_bps": self.delta_bps,
            "within_tolerance": self.within_tolerance,
            "components_match": self.components_match,
            "missing_components": list(self.missing_components),
            "extra_components": list(self.extra_components),
            "staff_minutes": self.staff_minutes,
            "system_seconds": self.system_seconds,
            "time_saved_minutes": self.time_saved_minutes,
            "week": self.week,
        }


@dataclass(frozen=True, slots=True)
class ComparisonReport:
    generated_at: datetime
    rows: tuple[ComparisonRow, ...]
    tolerance_paise: int | None
    review_status: str = "pending_human_review"

    @property
    def compared(self) -> tuple[ComparisonRow, ...]:
        return tuple(item for item in self.rows if item.status == "compared")

    @property
    def exact_price_count(self) -> int:
        return sum(1 for item in self.compared if item.delta_paise == 0)

    @property
    def components_match_rate(self) -> float:
        compared = self.compared
        if not compared:
            return 0.0
        return sum(1 for item in compared if item.components_match) / len(compared)

    def to_dict(self) -> dict[str, object]:
        return {
            "generated_at": self.generated_at.isoformat(),
            "tolerance_paise": self.tolerance_paise,
            "case_count": len(self.rows),
            "compared_count": len(self.compared),
            "exact_price_count": self.exact_price_count,
            "components_match_rate": round(self.components_match_rate, 4),
            "review_status": self.review_status,
            "rows": [item.to_dict() for item in self.rows],
        }

    def render_weekly(self) -> str:
        lines = [
            "# Shadow comparison — weekly review",
            "",
            "Synthetic staff quotes only. Nothing was sent and no decision was automated.",
            "Status: **pending human review**.",
            "",
        ]
        weeks = sorted({item.week for item in self.rows})
        for week in weeks:
            lines.extend(
                [
                    f"## {week}",
                    "",
                    "| Case | Staff | System | Δ bps | Components | Time saved |",
                    "|---|---|---|---|---|---|",
                ]
            )
            for item in (row for row in self.rows if row.week == week):
                if item.status != "compared":
                    lines.append(
                        f"| {item.case_id} | {item.staff_total_paise} | — | — | no system quote | — |"
                    )
                    continue
                components = "match" if item.components_match else "differs"
                lines.append(
                    f"| {item.case_id} | {item.staff_total_paise} | {item.system_total_paise} | "
                    f"{item.delta_bps} | {components} | {item.time_saved_minutes} min |"
                )
            lines.append("")
        lines.append(
            f"Cases: {len(self.rows)} · compared: {len(self.compared)} · exact prices: {self.exact_price_count}"
        )
        lines.append("")
        return "\n".join(lines)


def _integer(value: str, label: str) -> int:
    clean = value.strip()
    if not _INTEGER.fullmatch(clean):
        raise ValueError(f"{label} must be a non-negative integer, got {value!r}")
    return int(clean)


def load_staff_quotes(path: Path) -> tuple[StaffQuote, ...]:
    """Read the synthetic staff CSV; reject uncertain or duplicate rows."""

    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if tuple(reader.fieldnames or ()) != EXPECTED_COLUMNS:
            raise ValueError(f"staff CSV columns must be exactly {','.join(EXPECTED_COLUMNS)}")
        rows: list[StaffQuote] = []
        seen: set[str] = set()
        for number, row in enumerate(reader, start=2):
            case_id = (row.get("case_id") or "").strip()
            if not case_id or case_id in seen:
                raise ValueError(f"line {number}: blank or duplicate case_id {case_id!r}")
            seen.add(case_id)
            currency = (row.get("currency") or "").strip()
            if currency != "INR":
                raise ValueError(f"line {number}: only INR staff quotes are supported")
            components = tuple(
                sorted(
                    {
                        part.strip().lower()
                        for part in (row.get("components") or "").split(";")
                        if part.strip()
                    }
                )
            )
            if not components:
                raise ValueError(f"line {number}: at least one component is required")
            recorded = (row.get("recorded_at") or "").strip()
            try:
                date.fromisoformat(recorded)
            except ValueError as exc:
                raise ValueError(f"line {number}: invalid recorded_at {recorded!r}") from exc
            rows.append(
                StaffQuote(
                    case_id=case_id,
                    total_paise=_integer(row.get("staff_total_paise") or "", "staff_total_paise"),
                    currency=currency,
                    components=components,
                    minutes=_integer(row.get("minutes") or "", "minutes"),
                    recorded_at=recorded,
                )
            )
    return tuple(rows)


def system_from_replay(payload: Mapping[str, Any]) -> dict[str, SystemQuote]:
    """Take only successful replay outcomes; a failure is not a system quote."""

    result: dict[str, SystemQuote] = {}
    outcomes = payload.get("outcomes", [])
    if not isinstance(outcomes, list):
        raise ValueError("replay report has no outcomes list")
    for item in outcomes:
        if not isinstance(item, Mapping) or item.get("status") != "ok":
            continue
        case_id = item.get("case_id")
        total = item.get("total_paise")
        if not isinstance(case_id, str) or isinstance(total, bool) or not isinstance(total, int):
            continue
        raw_components = item.get("components", [])
        components = (
            tuple(
                sorted({str(part).strip().lower() for part in raw_components if str(part).strip()})
            )
            if isinstance(raw_components, list)
            else ()
        )
        seconds = item.get("seconds", 0.0)
        result[case_id] = SystemQuote(
            total_paise=total,
            components=components,
            seconds=float(seconds) if isinstance(seconds, (int, float)) else 0.0,
        )
    return result


def compare(
    staff: Sequence[StaffQuote],
    system: Mapping[str, SystemQuote],
    *,
    tolerance_paise: int | None = None,
    now: datetime | None = None,
) -> ComparisonReport:
    """Diff staff and system quotes; never approve, send or change a quote."""

    if tolerance_paise is not None and tolerance_paise < 0:
        raise ValueError("tolerance_paise must be non-negative")
    rows: list[ComparisonRow] = []
    for item in staff:
        week = f"{date.fromisoformat(item.recorded_at).isocalendar().year}-W{date.fromisoformat(item.recorded_at).isocalendar().week:02d}"
        reference = system.get(item.case_id)
        if reference is None:
            rows.append(
                ComparisonRow(
                    case_id=item.case_id,
                    status="no_system_quote",
                    staff_total_paise=item.total_paise,
                    system_total_paise=None,
                    delta_paise=None,
                    delta_bps=None,
                    within_tolerance=None,
                    components_match=None,
                    missing_components=(),
                    extra_components=(),
                    staff_minutes=item.minutes,
                    system_seconds=None,
                    time_saved_minutes=None,
                    week=week,
                )
            )
            continue
        delta = item.total_paise - reference.total_paise
        delta_bps = (delta * 10_000) // reference.total_paise if reference.total_paise > 0 else None
        missing = tuple(sorted(set(reference.components) - set(item.components)))
        extra = tuple(sorted(set(item.components) - set(reference.components)))
        rows.append(
            ComparisonRow(
                case_id=item.case_id,
                status="compared",
                staff_total_paise=item.total_paise,
                system_total_paise=reference.total_paise,
                delta_paise=delta,
                delta_bps=delta_bps,
                within_tolerance=abs(delta) <= tolerance_paise
                if tolerance_paise is not None
                else None,
                components_match=not missing and not extra,
                missing_components=missing,
                extra_components=extra,
                staff_minutes=item.minutes,
                system_seconds=reference.seconds,
                time_saved_minutes=round(item.minutes - reference.seconds / 60, 1),
                week=week,
            )
        )
    return ComparisonReport(
        generated_at=now or datetime.now(UTC),
        rows=tuple(rows),
        tolerance_paise=tolerance_paise,
    )


__all__ = [
    "EXPECTED_COLUMNS",
    "ComparisonReport",
    "ComparisonRow",
    "StaffQuote",
    "SystemQuote",
    "compare",
    "load_staff_quotes",
    "system_from_replay",
]
