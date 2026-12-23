"""CLI for the synthetic replay demo (task 018b)."""

from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path

from alembic import command
from alembic.config import Config

from travelos.core.config import Mode, get_settings
from travelos.core.db import build_engine, build_session_factory
from travelos.quotes.pdf import render_pdf
from travelos.replay.service import (
    DEFAULT_COUNT,
    DEFAULT_INQUIRIES,
    DEFAULT_PRESENTATION,
    load_cases,
    replay,
)
from travelos.resources import default_resource, in_source_checkout, resource_path

REPO_ROOT = default_resource("data").parent
DEFAULT_OUTPUT = Path("data/replay")
CHROMIUM_HELPER = (
    REPO_ROOT / "web" / "dashboard" / "tools" / "html_to_pdf.mjs"
    if in_source_checkout()
    else Path("web/dashboard/tools/html_to_pdf.mjs")
)


def chromium_pdf(html: str) -> bytes:
    """Print the renderer's HTML to a real PDF with the installed Chromium."""

    with tempfile.TemporaryDirectory() as directory:
        html_path = Path(directory) / "quote.html"
        pdf_path = Path(directory) / "quote.pdf"
        html_path.write_text(html, encoding="utf-8")
        completed = subprocess.run(
            ["node", str(CHROMIUM_HELPER), str(html_path), str(pdf_path)],
            check=False,
            capture_output=True,
            text=True,
        )
        if completed.returncode != 0 or not pdf_path.exists():
            raise RuntimeError(f"Chromium PDF engine failed: {completed.stderr[-300:]}")
        return pdf_path.read_bytes()


def migrate(url: str) -> None:
    config = (
        Config(str(REPO_ROOT / "alembic.ini"))
        if (REPO_ROOT / "alembic.ini").is_file()
        else Config()
    )
    config.set_main_option("script_location", str(resource_path("migrations")))
    config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    config.attributes["configure_logger"] = False
    command.upgrade(config, "head")


def _arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=DEFAULT_COUNT)
    parser.add_argument("--data", type=Path, default=DEFAULT_INQUIRIES)
    parser.add_argument("--presentation", type=Path, default=DEFAULT_PRESENTATION)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--database-url", default=None)
    parser.add_argument(
        "--pdf-engine",
        choices=("weasyprint", "chromium"),
        default="weasyprint",
        help="chromium prints the rendered HTML with the Playwright browser",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = _arguments(argv)
    settings = get_settings()
    if settings.mode is not Mode.TEST:
        print("Replay refuses to run outside MODE=test (nothing may be sent).")
        return 2
    if args.count < 1:
        print("--count must be at least 1")
        return 2

    cases = load_cases(args.data, args.count)
    if len(cases) < args.count:
        print(f"only {len(cases)} complete synthetic inquiries were found; need {args.count}")
        return 2

    output = Path(args.output_dir)
    output.mkdir(parents=True, exist_ok=True)
    server = None
    # The demo never uses an ambient configured database: it must be
    # reproducible from the committed synthetic fixtures alone.
    url = args.database_url
    if not url:
        try:
            import pgserver
        except ImportError:
            print("set DATABASE_URL or install the dev extra for the embedded Postgres")
            return 2
        server = pgserver.get_server(str(output / "pgdata"))  # type: ignore[attr-defined]
        url = server.get_uri().replace("postgresql://", "postgresql+psycopg://", 1)

    engine = build_engine(url)
    try:
        migrate(url)
        factory = build_session_factory(engine)
        with factory() as db:
            renderer: Callable[[str], bytes] = (
                chromium_pdf if args.pdf_engine == "chromium" else render_pdf
            )
            report = replay(
                db,
                cases,
                presentation_path=Path(args.presentation),
                output_dir=output,
                now=datetime.now(UTC),
                pdf_renderer=renderer,
                mode=settings.mode.value,
            )
            db.commit()
    finally:
        engine.dispose()
        if server is not None:
            server.cleanup()

    result_path = output / "replay_report.json"
    result_path.write_text(
        json.dumps(report.to_dict(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(
        f"replay: {report.ok_count}/{len(cases)} quotes with PDFs, "
        f"p95={report.p95_seconds:.3f}s, output={output}, report={result_path}"
    )
    for item in report.outcomes:
        if item.status != "ok":
            print(f"  {item.case_id}: {item.error}")
    return 0 if report.ok_count == len(cases) else 1


if __name__ == "__main__":
    raise SystemExit(main())
