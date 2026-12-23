"""Unit tests for the deterministic shadow-run report and go/no-go checklist."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from uuid import UUID, uuid4

import pytest

from travelos.shadow.errors import ShadowValidationError
from travelos.shadow.report import (
    ACCURACY_VALUES,
    OUTBOUND_ACTIONS,
    AuditEventSnapshot,
    Checklist,
    FeedbackSnapshot,
    IntakeSnapshot,
    ReportSnapshot,
    build_checklist,
    build_weekly_report,
)

WEEK = date(2026, 11, 2)  # Monday
MONDAY = datetime(2026, 11, 2, 0, 0, tzinfo=UTC)


def intake(
    occurred_at: datetime,
    *,
    intake_id: UUID | None = None,
    channel: str = "email",
) -> IntakeSnapshot:
    return IntakeSnapshot(
        id=intake_id or uuid4(),
        channel=channel,
        occurred_at=occurred_at,
        received_by=None,
    )


def feedback(
    intake_id: UUID,
    *,
    accuracy: str = "accurate",
    actual_action: str = "Synthetic action",
    changed_what: str | None = None,
    change_reason: str | None = None,
    near_miss: bool = False,
    near_miss_detail: str | None = None,
    staff_minutes: int = 10,
    system_seconds: int | None = None,
    staff_total_paise: int | None = None,
    system_total_paise: int | None = None,
    currency: str | None = None,
    recorded_at: datetime = MONDAY + timedelta(hours=12),
) -> FeedbackSnapshot:
    return FeedbackSnapshot(
        intake_id=intake_id,
        accuracy=accuracy,
        actual_action=actual_action,
        changed_what=changed_what,
        change_reason=change_reason,
        near_miss=near_miss,
        near_miss_detail=near_miss_detail,
        staff_minutes=staff_minutes,
        system_seconds=system_seconds,
        staff_total_paise=staff_total_paise,
        system_total_paise=system_total_paise,
        currency=currency,
        recorded_at=recorded_at,
    )


def test_weekly_report_requires_a_monday() -> None:
    with pytest.raises(ShadowValidationError, match="Monday"):
        build_weekly_report(
            week_start=date(2026, 11, 3),
            generated_at=MONDAY,
            intakes=[],
            feedback=[],
            audit_events=[],
        )


def test_weekly_report_requires_aware_generated_at() -> None:
    with pytest.raises(ShadowValidationError, match="timezone"):
        build_weekly_report(
            week_start=WEEK,
            generated_at=datetime(2026, 11, 2, 9, 0),
            intakes=[],
            feedback=[],
            audit_events=[],
        )


def test_weekly_report_uses_a_half_open_utc_week() -> None:
    before = intake(MONDAY - timedelta(seconds=1))
    start = intake(MONDAY)
    end_inside = intake(MONDAY + timedelta(days=7) - timedelta(seconds=1))
    after = intake(MONDAY + timedelta(days=7))

    report = build_weekly_report(
        week_start=WEEK,
        generated_at=MONDAY + timedelta(days=8),
        intakes=[before, start, end_inside, after],
        feedback=[],
        audit_events=[],
    )

    assert report.intake_count == 2
    assert report.missing_feedback_ids == (start.id, end_inside.id)
    assert report.missing_feedback_count == 2
    assert report.week_end == date(2026, 11, 9)


def test_weekly_report_aggregates_accuracy_price_time_and_outbound() -> None:
    first = intake(MONDAY + timedelta(hours=1))
    second = intake(MONDAY + timedelta(hours=2))
    third = intake(MONDAY + timedelta(hours=3))
    fourth = intake(MONDAY + timedelta(hours=4))
    rows = [
        feedback(
            first.id,
            accuracy="accurate",
            actual_action="Synthetic accurate action",
            staff_minutes=10,
            system_seconds=120,
            staff_total_paise=100_000,
            system_total_paise=100_000,
            currency="INR",
        ),
        feedback(
            second.id,
            accuracy="minor_edits",
            actual_action="Synthetic edited action",
            changed_what="Synthetic changed line",
            change_reason="Synthetic change reason",
            staff_minutes=15,
            system_seconds=300,
            staff_total_paise=105_000,
            system_total_paise=100_000,
            currency="INR",
        ),
        feedback(
            third.id,
            accuracy="major_edits",
            actual_action="Synthetic major action",
            near_miss=True,
            near_miss_detail="Synthetic near miss detail",
            staff_minutes=20,
            staff_total_paise=90_000,
            system_total_paise=100_000,
            currency="INR",
        ),
        feedback(
            fourth.id,
            accuracy="incorrect",
            actual_action="Synthetic unmeasured action",
            staff_minutes=5,
            system_seconds=30,
            staff_total_paise=1_000,
            system_total_paise=1_500,
            currency="USD",
        ),
    ]
    audit_events = [
        AuditEventSnapshot("quote.sent", MONDAY + timedelta(hours=5)),
        AuditEventSnapshot("quote.sent", MONDAY + timedelta(hours=6)),
        AuditEventSnapshot("channel.outbound_sent", MONDAY + timedelta(days=7)),
        AuditEventSnapshot("inquiry.created", MONDAY + timedelta(hours=5)),
    ]

    report = build_weekly_report(
        week_start=WEEK,
        generated_at=MONDAY + timedelta(days=8),
        intakes=[first, second, third, fourth],
        feedback=rows,
        audit_events=audit_events,
    )

    assert report.feedback_count == 4
    assert report.feedback_coverage_bps == 10_000
    assert report.accuracy_counts == {
        "accurate": 1,
        "minor_edits": 1,
        "major_edits": 1,
        "incorrect": 1,
        "not_used": 0,
    }
    assert report.accuracy_bps == {
        "accurate": 2_500,
        "minor_edits": 2_500,
        "major_edits": 2_500,
        "incorrect": 2_500,
        "not_used": 0,
    }
    assert report.changed_count == 1
    assert report.near_miss_count == 1
    assert report.staff_minutes_total == 50
    assert report.measured_time_count == 3
    assert report.system_seconds_total == 450
    # (10*60-120) + (15*60-300) + (5*60-30) = 480 + 600 + 270
    assert report.time_saved_seconds_total == 1_350

    by_currency = {stats.currency: stats for stats in report.price_stats}
    assert set(by_currency) == {"INR", "USD"}
    inr = by_currency["INR"]
    assert inr.compared_count == 3
    assert inr.exact_count == 1
    assert inr.exact_bps == 3_333
    assert inr.delta_sum_paise == 5_000 - 10_000
    assert inr.max_abs_delta_paise == 10_000
    usd = by_currency["USD"]
    assert usd.compared_count == 1
    assert usd.exact_count == 0
    assert usd.exact_bps == 0
    assert usd.delta_sum_paise == -500
    assert usd.max_abs_delta_paise == 500

    assert report.outbound_event_count == 2
    assert report.outbound_event_counts == {"quote.sent": 2}
    assert report.missing_feedback_ids == ()

    summary = report.to_summary()
    assert summary["intake_count"] == 4
    assert summary["feedback_count"] == 4
    assert summary["accuracy_bps"] == report.accuracy_bps
    assert summary["price_stats"] == [
        {
            "currency": "INR",
            "compared_count": 3,
            "exact_count": 1,
            "exact_bps": 3_333,
            "delta_sum_paise": -5_000,
            "max_abs_delta_paise": 10_000,
        },
        {
            "currency": "USD",
            "compared_count": 1,
            "exact_count": 0,
            "exact_bps": 0,
            "delta_sum_paise": -500,
            "max_abs_delta_paise": 500,
        },
    ]
    assert summary["outbound_event_count"] == 2
    assert summary["outbound_event_counts"] == {"quote.sent": 2}
    summary_text = str(summary)
    for marker in (
        "Synthetic accurate action",
        "Synthetic edited action",
        "Synthetic changed line",
        "Synthetic change reason",
        "Synthetic near miss detail",
    ):
        assert marker not in summary_text

    markdown = report.to_markdown()
    assert "Shadow run weekly review: 2026-11-02 to 2026-11-09" in markdown
    for marker in (
        "Synthetic accurate action",
        "Synthetic edited action",
        "Synthetic changed line",
        "Synthetic change reason",
        "Synthetic near miss detail",
        "quote.sent",
        "USD",
    ):
        assert marker in markdown
    assert "No outbound audit events" not in markdown


def test_weekly_report_handles_empty_and_unmeasured_data() -> None:
    report = build_weekly_report(
        week_start=WEEK,
        generated_at=MONDAY + timedelta(days=7),
        intakes=[],
        feedback=[],
        audit_events=[],
    )

    assert report.intake_count == 0
    assert report.feedback_count == 0
    assert report.feedback_coverage_bps == 0
    assert report.accuracy_counts == dict.fromkeys(ACCURACY_VALUES, 0)
    assert report.accuracy_bps == dict.fromkeys(ACCURACY_VALUES, 0)
    assert report.price_stats == ()
    assert report.measured_time_count == 0
    assert report.system_seconds_total is None
    assert report.time_saved_seconds_total is None
    assert report.outbound_event_counts == {}

    markdown = report.to_markdown()
    assert "No staff feedback was recorded." in markdown
    assert "No price comparisons were recorded." in markdown
    assert "No outbound audit events were recorded in this period." in markdown


def test_weekly_report_missing_feedback_ids_only_appear_in_markdown() -> None:
    first = intake(MONDAY)
    second = intake(MONDAY + timedelta(hours=1))
    report = build_weekly_report(
        week_start=WEEK,
        generated_at=MONDAY + timedelta(days=8),
        intakes=[first, second],
        feedback=[feedback(first.id)],
        audit_events=[],
    )

    assert report.missing_feedback_ids == (second.id,)
    assert report.to_summary()["missing_feedback_count"] == 1
    assert str(second.id) not in str(report.to_summary())
    assert str(second.id) in report.to_markdown()


def test_weekly_report_ignores_feedback_for_intakes_outside_the_week() -> None:
    inside = intake(MONDAY)
    outside = intake(MONDAY + timedelta(days=8))
    report = build_weekly_report(
        week_start=WEEK,
        generated_at=MONDAY + timedelta(days=9),
        intakes=[inside, outside],
        feedback=[feedback(outside.id, accuracy="incorrect")],
        audit_events=[],
    )

    assert report.intake_count == 1
    assert report.feedback_count == 0
    assert report.accuracy_counts["incorrect"] == 0


def test_weekly_report_coverage_uses_integer_basis_points() -> None:
    intakes = [intake(MONDAY + timedelta(minutes=index)) for index in range(3)]
    report = build_weekly_report(
        week_start=WEEK,
        generated_at=MONDAY + timedelta(days=8),
        intakes=intakes,
        feedback=[feedback(intakes[0].id)],
        audit_events=[],
    )

    assert report.feedback_count == 1
    assert report.feedback_coverage_bps == 3_333


def test_checklist_requires_every_gate() -> None:
    now = datetime(2026, 12, 20, 9, 0, tzinfo=UTC)
    intakes = [
        intake(now - timedelta(days=30, seconds=1) + timedelta(seconds=index))
        for index in range(100)
    ]
    reports = [ReportSnapshot(week_start=date(2026, 11, 23), intake_count=100)]
    feedback_rows = [feedback(intakes[0].id)]
    checklist = build_checklist(
        now=now,
        intakes=intakes,
        feedback=feedback_rows,
        reports=reports,
        audit_events=[],
    )

    assert isinstance(checklist, Checklist)
    assert checklist.ready is True
    assert checklist.window_days == 30
    assert checklist.intake_count == 100
    assert checklist.feedback_count == 1
    assert checklist.outbound_event_count == 0
    assert {item.key: item.passed for item in checklist.items} == {
        "window_days": True,
        "intakes": True,
        "weekly_report": True,
        "feedback": True,
        "no_outbound": True,
    }
    as_dict = checklist.to_dict()
    assert as_dict["ready"] is True
    assert len(as_dict["items"]) == 5  # type: ignore[arg-type]
    assert all(item["passed"] for item in as_dict["items"])  # type: ignore[index]


def test_checklist_fails_closed_when_any_gate_is_missing() -> None:
    now = datetime(2026, 12, 20, 9, 0, tzinfo=UTC)
    intakes = [intake(now - timedelta(days=31)) for _ in range(99)]
    reports = [ReportSnapshot(week_start=date(2026, 11, 23), intake_count=0)]
    checklist = build_checklist(
        now=now,
        intakes=intakes,
        feedback=[],
        reports=reports,
        audit_events=[],
    )

    passed = {item.key: item.passed for item in checklist.items}
    assert checklist.ready is False
    assert passed["window_days"] is True
    assert passed["intakes"] is False
    assert passed["weekly_report"] is False
    assert passed["feedback"] is False
    assert passed["no_outbound"] is True


def test_checklist_window_rounds_down_and_clamps_future_intakes() -> None:
    now = datetime(2026, 12, 20, 9, 0, tzinfo=UTC)
    almost = build_checklist(
        now=now,
        intakes=[intake(now - timedelta(days=30) + timedelta(seconds=1))],
        feedback=[],
        reports=[],
        audit_events=[],
    )
    assert almost.window_days == 29
    future = build_checklist(
        now=now,
        intakes=[intake(now + timedelta(days=1))],
        feedback=[],
        reports=[],
        audit_events=[],
    )
    assert future.window_days == 0


def test_checklist_outbound_window_starts_at_earliest_intake() -> None:
    now = datetime(2026, 12, 20, 9, 0, tzinfo=UTC)
    earliest = now - timedelta(days=30)
    intakes = [intake(earliest)]
    events = [
        AuditEventSnapshot("quote.sent", earliest - timedelta(days=1)),
        AuditEventSnapshot("channel.outbound_sent", earliest + timedelta(days=1)),
        AuditEventSnapshot("social.post_published", now + timedelta(seconds=1)),
        AuditEventSnapshot("inquiry.created", earliest + timedelta(days=1)),
    ]

    checklist = build_checklist(
        now=now,
        intakes=intakes,
        feedback=[],
        reports=[],
        audit_events=events,
    )

    assert checklist.outbound_event_count == 1
    assert {item.key: item.passed for item in checklist.items}["no_outbound"] is False


def test_checklist_without_intakes_checks_all_outbound_events_up_to_now() -> None:
    now = datetime(2026, 12, 20, 9, 0, tzinfo=UTC)
    events = [
        AuditEventSnapshot(action, now - timedelta(days=1)) for action in sorted(OUTBOUND_ACTIONS)
    ]
    events.append(AuditEventSnapshot("quote.sent", now + timedelta(seconds=1)))

    checklist = build_checklist(
        now=now,
        intakes=[],
        feedback=[],
        reports=[],
        audit_events=events,
    )

    assert checklist.earliest_intake_at is None
    assert checklist.outbound_event_count == len(OUTBOUND_ACTIONS)
    assert checklist.to_dict()["earliest_intake_at"] is None
