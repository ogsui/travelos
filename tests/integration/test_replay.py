"""Integration tests for the synthetic replay demo (task 018b).

Everything here uses the committed synthetic dataset and a fake PDF renderer so
the suite does not need the optional WeasyPrint extra. The CLI itself is verified
with a stubbed replay call; the real PDF path is exercised by the demo run.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from travelos.core.config import Mode, Settings
from travelos.replay import cli
from travelos.replay.service import DEFAULT_COUNT, load_cases, replay

ROOT = Path(__file__).resolve().parents[2]


def fake_pdf(_html: str) -> bytes:
    return b"%PDF-1.4 synthetic replay fixture\n"


def test_load_cases_selects_complete_synthetic_inquiries() -> None:
    cases = load_cases(ROOT / "data" / "synthetic" / "inquiries.jsonl", DEFAULT_COUNT)

    assert len(cases) == 20
    assert cases[0].id == "inq_0001"
    assert cases[0].requirement.destinations == ["Goa"]
    assert "Need a return flight" in cases[0].raw_message


def test_replay_creates_quotes_and_pdfs(db: Session, tmp_path: Path) -> None:
    cases = load_cases(ROOT / "data" / "synthetic" / "inquiries.jsonl", DEFAULT_COUNT)

    report = replay(
        db,
        cases,
        presentation_path=ROOT / "data" / "synthetic" / "quote_presentation.yaml",
        output_dir=tmp_path,
        pdf_renderer=fake_pdf,
    )

    assert report.ok_count == 20
    assert all(item.status == "ok" for item in report.outcomes)
    assert all(item.total_paise and item.total_paise > 0 for item in report.outcomes)
    assert all(item.pdf_sha256 for item in report.outcomes)
    assert report.p95_seconds >= 0
    assert len(list(tmp_path.glob("*.pdf"))) == 20
    first = tmp_path / "inq_0001.pdf"
    assert first.read_bytes().startswith(b"%PDF")

    payload = report.to_dict()
    assert payload["case_count"] == 20
    assert payload["mode"] == "test"
    assert payload["outcomes"][0]["quote_id"]


def test_cli_writes_a_report_and_refuses_other_modes(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, database_url: str
) -> None:
    from travelos.replay.service import ReplayOutcome, ReplayReport

    def fake_replay(_db: Session, _cases: object, **_: object) -> ReplayReport:
        return ReplayReport(
            generated_at=datetime.now(UTC),
            mode="test",
            outcomes=(
                ReplayOutcome(
                    case_id="inq_0001",
                    quote_id=None,
                    revision=1,
                    total_paise=100,
                    pdf_path=str(tmp_path / "inq_0001.pdf"),
                    pdf_sha256="abc",
                    seconds=0.1,
                    status="ok",
                    error=None,
                ),
            ),
        )

    monkeypatch.setattr(cli, "replay", fake_replay)
    assert (
        cli.main(
            [
                "--count",
                "1",
                "--output-dir",
                str(tmp_path),
                "--database-url",
                database_url,
            ]
        )
        == 0
    )
    payload = json.loads((tmp_path / "replay_report.json").read_text(encoding="utf-8"))
    assert payload["ok_count"] == 1

    monkeypatch.setattr(
        cli,
        "get_settings",
        lambda: Settings(_env_file=None, mode=Mode.SHADOW),
    )
    assert cli.main(["--count", "1", "--output-dir", str(tmp_path)]) == 2
