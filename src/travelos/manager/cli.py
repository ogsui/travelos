"""CLI for the manager sweep (task 035).

The stuck-age threshold is owner-supplied (no default). Urgent paging stays
fail-closed and is not performed by this job; it creates alerts and tasks only.
"""

from __future__ import annotations

import argparse
from datetime import UTC, datetime, timedelta

from travelos.core.config import get_settings
from travelos.core.db import build_engine, build_session_factory, session_scope
from travelos.manager.service import ManagerService


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run SLA, DLQ and graduation sweeps")
    parser.add_argument("--max-stuck-age-minutes", type=int, required=True)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.max_stuck_age_minutes < 1:
        raise SystemExit("max-stuck-age-minutes must be positive")
    settings = get_settings()
    factory = build_session_factory(
        build_engine(settings.effective_database_url, connect_timeout=3)
    )
    now = datetime.now(UTC)
    with session_scope(factory) as db:
        service = ManagerService(db)
        stuck = service.detect_stuck_workflows(
            now=now, max_age=timedelta(minutes=args.max_stuck_age_minutes)
        )
        sla = service.sla_breaches(now=now)
        dlq = service.review_dlq(now=now)
        digest = service.route_daily_digest(now=now)
        proposals = service.graduation_proposals(now=now)
    print(f"stuck={stuck} sla={sla} dlq={dlq} routing={digest} proposals={len(proposals)}")
    return 0


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    raise SystemExit(main())
