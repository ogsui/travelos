"""CLI for ops alerts and mock rehearsals (task 037).

Real backup and deploy adapters are not implemented: pass `--mock` explicitly
to run a rehearsal. Alert thresholds are required arguments; no policy is
defaulted.
"""

from __future__ import annotations

import argparse

from travelos.core.config import get_settings
from travelos.core.db import build_engine, build_session_factory, session_scope
from travelos.observability.adapters import backup, deployer
from travelos.observability.service import OpsService


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Observability and ops rehearsals")
    parser.add_argument("--mock", action="store_true", help="use the deterministic mock adapter")
    sub = parser.add_subparsers(dest="command", required=True)
    alerts = sub.add_parser("alerts")
    for name in (
        "queue_depth",
        "error_rate_bps",
        "approval_latency_ms",
        "llm_cost_paise",
        "supplier_failures",
    ):
        alerts.add_argument(f"--{name.replace('_', '-')}", type=int, required=True)
    restore = sub.add_parser("restore-drill")
    restore.add_argument("--snapshot-name", required=True)
    rollback = sub.add_parser("rollback")
    rollback.add_argument("--plan-key", required=True)
    rollback.add_argument("--role", choices=("owner", "admin"), required=True)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    settings = get_settings()
    factory = build_session_factory(
        build_engine(settings.effective_database_url, connect_timeout=3)
    )
    with session_scope(factory) as db:
        service = OpsService(
            db,
            backup_adapter=backup(args.mock) if args.command == "restore-drill" else None,
            deploy_adapter=deployer(args.mock) if args.command == "rollback" else None,
        )
        if args.command == "alerts":
            rules = {
                name: getattr(args, name)
                for name in (
                    "queue_depth",
                    "error_rate_bps",
                    "approval_latency_ms",
                    "llm_cost_paise",
                    "supplier_failures",
                )
            }
            print(f"alerts_created={service.evaluate_alerts(rules, {})}")
        elif args.command == "restore-drill":
            print(f"restore={service.restore_drill(args.snapshot_name).external_ref}")
        else:
            ref = service.rollback_rehearsal(args.plan_key, role=args.role).external_ref
            print(f"rollback={ref}")
    return 0


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    raise SystemExit(main())
