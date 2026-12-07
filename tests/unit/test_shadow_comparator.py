"""Unit tests for the shadow comparator (task 018c)."""

from __future__ import annotations

from pathlib import Path

import pytest

from travelos.shadow.comparator import (
    StaffQuote,
    SystemQuote,
    compare,
    load_staff_quotes,
    system_from_replay,
)

CSV = """case_id,staff_total_paise,currency,components,minutes,recorded_at
inq_0001,110000,INR,flight;hotel;transfer,60,2026-11-30
inq_0002,90000,INR,flight;hotel,45,2026-12-01
"""


def write_csv(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "staff.csv"
    path.write_text(text, encoding="utf-8")
    return path


def test_load_staff_quotes_parses_integer_paise_and_components(tmp_path: Path) -> None:
    rows = load_staff_quotes(write_csv(tmp_path, CSV))

    assert rows[0] == StaffQuote(
        case_id="inq_0001",
        total_paise=110_000,
        currency="INR",
        components=("flight", "hotel", "transfer"),
        minutes=60,
        recorded_at="2026-11-30",
    )
    assert rows[1].components == ("flight", "hotel")


@pytest.mark.parametrize(
    "bad",
    [
        CSV.replace("110000", "1100.00"),
        CSV.replace("INR", "USD"),
        CSV.replace("60,2026-11-30", "-1,2026-11-30"),
        CSV.replace("case_id,", "case_id,extra,"),
        CSV + CSV.splitlines()[1] + "\n",
    ],
)
def test_load_staff_quotes_rejects_invalid_rows(tmp_path: Path, bad: str) -> None:
    with pytest.raises(ValueError):
        load_staff_quotes(write_csv(tmp_path, bad))


def test_system_from_replay_reads_totals_components_and_seconds() -> None:
    payload = {
        "outcomes": [
            {
                "case_id": "inq_0001",
                "status": "ok",
                "total_paise": 108_400,
                "components": ["flight", "hotel", "transfer"],
                "seconds": 1.5,
            },
            {"case_id": "inq_0002", "status": "error", "total_paise": None},
        ]
    }

    system = system_from_replay(payload)

    assert system["inq_0001"] == SystemQuote(
        total_paise=108_400,
        components=("flight", "hotel", "transfer"),
        seconds=1.5,
    )
    assert "inq_0002" not in system


def test_compare_computes_deltas_components_and_time_without_auto_approval(
    tmp_path: Path,
) -> None:
    staff = load_staff_quotes(write_csv(tmp_path, CSV))
    system = {
        "inq_0001": SystemQuote(108_400, ("flight", "hotel", "transfer"), 1.5),
        "inq_0002": SystemQuote(95_000, ("flight", "hotel"), 1.2),
    }

    report = compare(staff, system, tolerance_paise=2_000)

    first = report.rows[0]
    assert first.delta_paise == 1_600
    assert first.within_tolerance is True
    assert first.components_match is True
    assert first.time_saved_minutes > 0
    assert first.week == "2026-W49"
    assert report.exact_price_count == 0
    assert report.components_match_rate == 1.0
    assert report.review_status == "pending_human_review"
    assert report.rows[1].delta_paise == -5_000

    markdown = report.render_weekly()
    assert "2026-W49" in markdown
    assert "pending human review" in markdown
    assert "inq_0001" in markdown


def test_compare_marks_unmatched_cases_and_untoleranced_deltas(tmp_path: Path) -> None:
    staff = load_staff_quotes(write_csv(tmp_path, CSV))
    report = compare(staff, {"inq_0001": SystemQuote(108_400, ("flight",), 1.0)})

    assert report.rows[0].components_match is False
    assert "hotel" in report.rows[0].extra_components
    assert report.rows[0].within_tolerance is None
    assert report.rows[1].delta_paise is None
    assert report.rows[1].status == "no_system_quote"
