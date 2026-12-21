"""CLI for privacy retention purge.

All three retention periods must be set in the environment/settings. Missing
configuration fails closed with exit code 2 and purges nothing.
"""

from __future__ import annotations

import argparse

from travelos.core.config import get_settings
from travelos.core.db import build_engine, build_session_factory, session_scope
from travelos.privacy.errors import PrivacyConfigError
from travelos.privacy.retention import RetentionService


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Privacy retention purge")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("retention", help="purge rows past the configured retention periods")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    parse_args(argv)
    settings = get_settings()
    service = RetentionService.from_settings(settings)
    try:
        service.ensure_configured()
    except PrivacyConfigError as exc:
        print(f"NEEDS_CONFIG: {exc}")
        return 2
    factory = build_session_factory(
        build_engine(settings.effective_database_url, connect_timeout=3)
    )
    with session_scope(factory) as db:
        report = service.purge(db)
    print(
        f"messages_deleted={report.messages_deleted} "
        f"travellers_anonymised={report.travellers_anonymised} "
        f"analytics_digests_deleted={report.analytics_digests_deleted} "
        f"analytics_recommendations_deleted={report.analytics_recommendations_deleted}"
    )
    return 0


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    raise SystemExit(main())
