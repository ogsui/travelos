"""Pure deterministic aggregation for the 30-day shadow run.

No clock, database, network or LLM is used here. Callers pass snapshots; the
weekly report and go/no-go checklist are computed from them in integer paise and
basis points. The JSON summary carries aggregates only; free-text staff notes
appear only in the encrypted markdown content.
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID

from travelos.shadow.errors import ShadowValidationError

ACCURACY_VALUES: tuple[str, ...] = (
    "accurate",
    "minor_edits",
    "major_edits",
    "incorrect",
    "not_used",
)
OUTBOUND_ACTIONS: frozenset[str] = frozenset(
    {
        "quote.sent",
        "channel.outbound_sent",
        "social.post_published",
        "seo.page_published",
        "postsales.testimonial_published",
    }
)
REQUIRED_WINDOW_DAYS = 30
REQUIRED_INTAKES = 100


@dataclass(frozen=True, slots=True)
class IntakeSnapshot:
    id: UUID
    channel: str
    occurred_at: datetime
    received_by: UUID | None


@dataclass(frozen=True, slots=True)
class FeedbackSnapshot:
    intake_id: UUID
    accuracy: str
    actual_action: str
    changed_what: str | None
    change_reason: str | None
    near_miss: bool
    near_miss_detail: str | None
    staff_minutes: int
    system_seconds: int | None
    staff_total_paise: int | None
    system_total_paise: int | None
    currency: str | None
    recorded_at: datetime


@dataclass(frozen=True, slots=True)
class AuditEventSnapshot:
    action: str
    at: datetime


@dataclass(frozen=True, slots=True)
class ReportSnapshot:
    week_start: date
    intake_count: int


@dataclass(frozen=True, slots=True)
class PriceStats:
    currency: str
    compared_count: int
    exact_count: int
    exact_bps: int
    delta_sum_paise: int
    max_abs_delta_paise: int

    def to_dict(self) -> dict[str, int | str]:
        return {
            "currency": self.currency,
            "compared_count": self.compared_count,
            "exact_count": self.exact_count,
            "exact_bps": self.exact_bps,
            "delta_sum_paise": self.delta_sum_paise,
            "max_abs_delta_paise": self.max_abs_delta_paise,
        }


@dataclass(frozen=True, slots=True)
class FeedbackRow:
    intake: IntakeSnapshot
    feedback: FeedbackSnapshot


@dataclass(frozen=True, slots=True)
class WeeklyReport:
    week_start: date
    week_end: date
    generated_at: datetime
    intake_count: int
    feedback_count: int
    feedback_coverage_bps: int
    missing_feedback_ids: tuple[UUID, ...]
    accuracy_counts: dict[str, int]
    accuracy_bps: dict[str, int]
    price_stats: tuple[PriceStats, ...]
    staff_minutes_total: int
    measured_time_count: int
    system_seconds_total: int | None
    time_saved_seconds_total: int | None
    near_miss_count: int
    changed_count: int
    outbound_event_count: int
    outbound_event_counts: dict[str, int]
    feedback_rows: tuple[FeedbackRow, ...]

    @property
    def missing_feedback_count(self) -> int:
        return len(self.missing_feedback_ids)

    def to_summary(self) -> dict[str, Any]:
        return {
            "week_start": self.week_start.isoformat(),
            "week_end": self.week_end.isoformat(),
            "generated_at": self.generated_at.isoformat(),
            "intake_count": self.intake_count,
            "feedback_count": self.feedback_count,
            "feedback_coverage_bps": self.feedback_coverage_bps,
            "missing_feedback_count": self.missing_feedback_count,
            "accuracy_counts": dict(self.accuracy_counts),
            "accuracy_bps": dict(self.accuracy_bps),
            "price_stats": [stats.to_dict() for stats in self.price_stats],
            "staff_minutes_total": self.staff_minutes_total,
            "measured_time_count": self.measured_time_count,
            "system_seconds_total": self.system_seconds_total,
            "time_saved_seconds_total": self.time_saved_seconds_total,
            "near_miss_count": self.near_miss_count,
            "changed_count": self.changed_count,
            "outbound_event_count": self.outbound_event_count,
            "outbound_event_counts": dict(self.outbound_event_counts),
        }

    def to_markdown(self) -> str:
        lines: list[str] = [
            f"# Shadow run weekly review: {self.week_start.isoformat()} to "
            f"{self.week_end.isoformat()}",
            "",
            f"Generated at: {self.generated_at.isoformat()}",
            "",
            "This report is deterministic and contains only data recorded during the "
            "shadow run. Nothing was sent and no action was automated.",
            "",
            "## Summary",
            "",
            f"- Intakes: {self.intake_count}",
            f"- Staff feedback recorded: {self.feedback_count} "
            f"(coverage {self.feedback_coverage_bps} bps)",
            f"- Missing staff feedback: {self.missing_feedback_count}",
            f"- Near misses: {self.near_miss_count}",
            f"- Feedback with changed output: {self.changed_count}",
            f"- Outbound audit events: {self.outbound_event_count}",
            "",
            "## Accuracy",
            "",
        ]
        if self.feedback_count == 0:
            lines.append("No staff feedback was recorded.")
        else:
            for value in ACCURACY_VALUES:
                lines.append(
                    f"- {value}: {self.accuracy_counts[value]} ({self.accuracy_bps[value]} bps)"
                )
        lines.extend(["", "## Price comparison", ""])
        if not self.price_stats:
            lines.append("No price comparisons were recorded.")
        else:
            lines.extend(
                [
                    "| Currency | Compared | Exact | Exact rate (bps) | Delta sum (paise) | "
                    "Max abs delta (paise) |",
                    "|---|---|---|---|---|---|",
                ]
            )
            for stats in self.price_stats:
                lines.append(
                    f"| {stats.currency} | {stats.compared_count} | {stats.exact_count} | "
                    f"{stats.exact_bps} | {stats.delta_sum_paise} | "
                    f"{stats.max_abs_delta_paise} |"
                )
        lines.extend(
            [
                "",
                "## Time",
                "",
                f"- Staff minutes total: {self.staff_minutes_total}",
                f"- Feedback with measured system time: {self.measured_time_count}",
            ]
        )
        if self.system_seconds_total is None:
            lines.append("- System seconds total: not measured")
            lines.append("- Time saved seconds total: not measured")
        else:
            lines.append(f"- System seconds total: {self.system_seconds_total}")
            lines.append(f"- Time saved seconds total: {self.time_saved_seconds_total}")
        lines.extend(["", "## Outbound activity", ""])
        if self.outbound_event_count == 0:
            lines.append("No outbound audit events were recorded in this period.")
        else:
            for action in sorted(self.outbound_event_counts):
                lines.append(f"- {action}: {self.outbound_event_counts[action]}")
        lines.extend(["", "## Missing staff feedback", ""])
        if not self.missing_feedback_ids:
            lines.append("None.")
        else:
            for intake_id in self.missing_feedback_ids:
                lines.append(f"- {intake_id}")
        lines.extend(["", "## Staff feedback detail", ""])
        if not self.feedback_rows:
            lines.append("No staff feedback was recorded.")
        else:
            for row in self.feedback_rows:
                item = row.feedback
                lines.extend(
                    [
                        f"### Intake {row.intake.id} ({row.intake.channel})",
                        "",
                        f"- Accuracy: {item.accuracy}",
                        f"- Recorded at: {item.recorded_at.isoformat()}",
                        f"- Staff minutes: {item.staff_minutes}",
                        "- System seconds: "
                        + (
                            str(item.system_seconds)
                            if item.system_seconds is not None
                            else "not measured"
                        ),
                        f"- Actual action: {item.actual_action}",
                    ]
                )
                if item.changed_what is not None:
                    lines.append(f"- Changed what: {item.changed_what}")
                if item.change_reason is not None:
                    lines.append(f"- Change reason: {item.change_reason}")
                if item.staff_total_paise is not None and item.system_total_paise is not None:
                    lines.append(
                        f"- Price comparison: staff {item.staff_total_paise} paise vs system "
                        f"{item.system_total_paise} paise ({item.currency})"
                    )
                if item.near_miss:
                    lines.append(
                        "- Near miss: yes"
                        + (
                            f" - {item.near_miss_detail}"
                            if item.near_miss_detail is not None
                            else ""
                        )
                    )
                else:
                    lines.append("- Near miss: no")
                lines.append("")
        return "\n".join(lines).rstrip() + "\n"


def _aware_utc(value: datetime, label: str) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ShadowValidationError(f"{label} must include a timezone")
    return value.astimezone(UTC)


def _basis_points(part: int, total: int) -> int:
    if total <= 0:
        return 0
    return (part * 10_000) // total


def _outbound_counts(
    events: list[AuditEventSnapshot], *, start: datetime, end: datetime
) -> dict[str, int]:
    counts: dict[str, int] = defaultdict(int)
    for event in events:
        if event.action not in OUTBOUND_ACTIONS:
            continue
        at = _aware_utc(event.at, "audit event time")
        if start <= at < end:
            counts[event.action] += 1
    return {action: counts[action] for action in sorted(counts)}


def build_weekly_report(
    *,
    week_start: date,
    generated_at: datetime,
    intakes: list[IntakeSnapshot],
    feedback: list[FeedbackSnapshot],
    audit_events: list[AuditEventSnapshot],
) -> WeeklyReport:
    """Aggregate one Monday-to-Monday UTC week from supplied snapshots."""

    if week_start.weekday() != 0:
        raise ShadowValidationError("week_start must be a Monday")
    generated = _aware_utc(generated_at, "generated_at")
    start = datetime(week_start.year, week_start.month, week_start.day, tzinfo=UTC)
    end = start + timedelta(days=7)

    in_week = [
        intake
        for intake in intakes
        if start <= _aware_utc(intake.occurred_at, "intake occurred_at") < end
    ]
    in_week.sort(key=lambda intake: (intake.occurred_at, str(intake.id)))
    by_id = {intake.id: intake for intake in in_week}
    feedback_by_intake: dict[UUID, FeedbackSnapshot] = {}
    for item in feedback:
        if item.intake_id not in by_id:
            continue
        if item.accuracy not in ACCURACY_VALUES:
            raise ShadowValidationError(f"unknown accuracy value: {item.accuracy!r}")
        feedback_by_intake[item.intake_id] = item

    rows = tuple(
        FeedbackRow(intake=intake, feedback=feedback_by_intake[intake.id])
        for intake in in_week
        if intake.id in feedback_by_intake
    )
    missing_ids = tuple(intake.id for intake in in_week if intake.id not in feedback_by_intake)
    feedback_count = len(rows)

    accuracy_counts = dict.fromkeys(ACCURACY_VALUES, 0)
    for row in rows:
        accuracy_counts[row.feedback.accuracy] += 1
    accuracy_bps = {
        value: _basis_points(count, feedback_count) for value, count in accuracy_counts.items()
    }

    price_groups: dict[str, list[tuple[int, int]]] = defaultdict(list)
    for row in rows:
        item = row.feedback
        if (
            item.staff_total_paise is not None
            and item.system_total_paise is not None
            and item.currency is not None
        ):
            price_groups[item.currency].append((item.staff_total_paise, item.system_total_paise))

    price_stats: list[PriceStats] = []
    for currency in sorted(price_groups):
        pairs = price_groups[currency]
        deltas = [staff - system for staff, system in pairs]
        compared = len(deltas)
        exact = sum(1 for delta in deltas if delta == 0)
        price_stats.append(
            PriceStats(
                currency=currency,
                compared_count=compared,
                exact_count=exact,
                exact_bps=_basis_points(exact, compared),
                delta_sum_paise=sum(deltas),
                max_abs_delta_paise=max(abs(delta) for delta in deltas),
            )
        )

    staff_minutes_total = sum(row.feedback.staff_minutes for row in rows)
    measured = [row.feedback for row in rows if row.feedback.system_seconds is not None]
    measured_time_count = len(measured)
    if measured_time_count:
        system_seconds_total: int | None = sum(item.system_seconds or 0 for item in measured)
        time_saved_seconds_total: int | None = sum(
            item.staff_minutes * 60 - (item.system_seconds or 0) for item in measured
        )
    else:
        system_seconds_total = None
        time_saved_seconds_total = None

    near_miss_count = sum(1 for row in rows if row.feedback.near_miss)
    changed_count = sum(1 for row in rows if row.feedback.changed_what is not None)
    outbound_counts = _outbound_counts(audit_events, start=start, end=end)

    return WeeklyReport(
        week_start=week_start,
        week_end=week_start + timedelta(days=7),
        generated_at=generated,
        intake_count=len(in_week),
        feedback_count=feedback_count,
        feedback_coverage_bps=_basis_points(feedback_count, len(in_week)),
        missing_feedback_ids=missing_ids,
        accuracy_counts=accuracy_counts,
        accuracy_bps=accuracy_bps,
        price_stats=tuple(price_stats),
        staff_minutes_total=staff_minutes_total,
        measured_time_count=measured_time_count,
        system_seconds_total=system_seconds_total,
        time_saved_seconds_total=time_saved_seconds_total,
        near_miss_count=near_miss_count,
        changed_count=changed_count,
        outbound_event_count=sum(outbound_counts.values()),
        outbound_event_counts=outbound_counts,
        feedback_rows=rows,
    )


@dataclass(frozen=True, slots=True)
class ChecklistItem:
    key: str
    label: str
    passed: bool
    detail: str

    def to_dict(self) -> dict[str, object]:
        return {
            "key": self.key,
            "label": self.label,
            "passed": self.passed,
            "detail": self.detail,
        }


@dataclass(frozen=True, slots=True)
class Checklist:
    ready: bool
    items: tuple[ChecklistItem, ...]
    window_days: int
    earliest_intake_at: datetime | None
    intake_count: int
    feedback_count: int
    outbound_event_count: int
    checked_at: datetime

    def to_dict(self) -> dict[str, object]:
        return {
            "ready": self.ready,
            "items": [item.to_dict() for item in self.items],
            "window_days": self.window_days,
            "required_window_days": REQUIRED_WINDOW_DAYS,
            "earliest_intake_at": (
                self.earliest_intake_at.isoformat() if self.earliest_intake_at is not None else None
            ),
            "intake_count": self.intake_count,
            "required_intakes": REQUIRED_INTAKES,
            "feedback_count": self.feedback_count,
            "outbound_event_count": self.outbound_event_count,
            "checked_at": self.checked_at.isoformat(),
        }


def build_checklist(
    *,
    now: datetime,
    intakes: list[IntakeSnapshot],
    feedback: list[FeedbackSnapshot],
    reports: list[ReportSnapshot],
    audit_events: list[AuditEventSnapshot],
) -> Checklist:
    """Evaluate every go/no-go gate; any missing gate makes the result not ready."""

    checked_at = _aware_utc(now, "now")
    earliest = min(
        (_aware_utc(intake.occurred_at, "intake occurred_at") for intake in intakes),
        default=None,
    )
    if earliest is None:
        window_days = 0
    else:
        delta_seconds = (checked_at - earliest).total_seconds()
        window_days = max(0, math.floor(delta_seconds / 86_400))

    outbound = 0
    for event in audit_events:
        if event.action not in OUTBOUND_ACTIONS:
            continue
        at = _aware_utc(event.at, "audit event time")
        if at > checked_at:
            continue
        if earliest is not None and at < earliest:
            continue
        outbound += 1

    intake_count = len(intakes)
    feedback_count = len(feedback)
    has_report = any(report.intake_count > 0 for report in reports)

    items = (
        ChecklistItem(
            key="window_days",
            label=f"Shadow window is at least {REQUIRED_WINDOW_DAYS} days",
            passed=window_days >= REQUIRED_WINDOW_DAYS,
            detail=f"{window_days} day(s) from earliest intake to now",
        ),
        ChecklistItem(
            key="intakes",
            label=f"At least {REQUIRED_INTAKES} real inquiries received",
            passed=intake_count >= REQUIRED_INTAKES,
            detail=f"{intake_count} intake(s) recorded",
        ),
        ChecklistItem(
            key="weekly_report",
            label="At least one weekly report generated with intake data",
            passed=has_report,
            detail=(
                "found a weekly report with intake data"
                if has_report
                else "no weekly report with intake data yet"
            ),
        ),
        ChecklistItem(
            key="feedback",
            label="At least one staff feedback record",
            passed=feedback_count >= 1,
            detail=f"{feedback_count} feedback record(s) recorded",
        ),
        ChecklistItem(
            key="no_outbound",
            label="No outbound audit events in the shadow window",
            passed=outbound == 0,
            detail=f"{outbound} outbound audit event(s) in the shadow window",
        ),
    )
    return Checklist(
        ready=all(item.passed for item in items),
        items=items,
        window_days=window_days,
        earliest_intake_at=earliest,
        intake_count=intake_count,
        feedback_count=feedback_count,
        outbound_event_count=outbound,
        checked_at=checked_at,
    )


__all__ = [
    "ACCURACY_VALUES",
    "OUTBOUND_ACTIONS",
    "REQUIRED_INTAKES",
    "REQUIRED_WINDOW_DAYS",
    "AuditEventSnapshot",
    "Checklist",
    "ChecklistItem",
    "FeedbackRow",
    "FeedbackSnapshot",
    "IntakeSnapshot",
    "PriceStats",
    "ReportSnapshot",
    "WeeklyReport",
    "build_checklist",
    "build_weekly_report",
]
