"""CLI for the weekly digest and recommendation job (task 034).

Thresholds are owner-supplied required arguments: no business policy is
defaulted here. Delivery is optional and always creates an approval-gated draft
for a verified, consented contact; nothing is sent directly.
"""

from __future__ import annotations

import argparse
from datetime import UTC, datetime
from uuid import UUID

from travelos.analytics.service import AnalyticsDigestService
from travelos.core.config import get_settings
from travelos.core.db import build_engine, build_session_factory, session_scope


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build a weekly analytics digest")
    parser.add_argument("--min-margin-bps", type=int, required=True)
    parser.add_argument("--min-repeat-bps", type=int, required=True)
    parser.add_argument("--contact-id", type=UUID)
    parser.add_argument("--channel", choices=("email", "whatsapp"), default="email")
    parser.add_argument("--owner-user-id", type=UUID, required=True)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    settings = get_settings()
    factory = build_session_factory(
        build_engine(settings.effective_database_url, connect_timeout=3)
    )
    now = datetime.now(UTC)
    with session_scope(factory) as db:
        service = AnalyticsDigestService(db)
        digest = service.build_weekly_digest(now=now, created_by=args.owner_user_id)
        items = service.create_recommendations(
            now=now,
            min_margin_bps=args.min_margin_bps,
            min_repeat_bps=args.min_repeat_bps,
            created_by=args.owner_user_id,
        )
        if args.contact_id is not None:
            service.deliver_digest(
                digest.id,
                contact_id=args.contact_id,
                channel=args.channel,
                purpose="reminders",
            )
    print(
        f"digest={digest.id} recommendations={len(items)} delivered={args.contact_id is not None}"
    )
    return 0


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    raise SystemExit(main())
