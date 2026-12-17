"""CLI for the SEO content-refresh job (task 030).

Creates idempotent human tasks for published pages due for review. It never
publishes, edits content or calls an external API.
"""

from __future__ import annotations

from datetime import UTC, datetime

from travelos.core.config import get_settings
from travelos.core.db import build_engine, build_session_factory, session_scope
from travelos.seo.service import SeoService


def main() -> int:
    settings = get_settings()
    factory = build_session_factory(
        build_engine(settings.effective_database_url, connect_timeout=3)
    )
    with session_scope(factory) as db:
        created = SeoService(db).create_refresh_tasks(now=datetime.now(UTC))
    print(f"seo refresh tasks created: {created}")
    return 0


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    raise SystemExit(main())
