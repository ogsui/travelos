"""CLI for accounting exports and reconciliation (task 036).

No real workbook or accounting format is implemented. The mock exporter runs
only when the operator explicitly passes `--mock-exporter`; otherwise the job
fails closed with NEEDS_CONFIG.
"""

from __future__ import annotations

import argparse
from uuid import UUID

from travelos.accounting.adapters import workbook
from travelos.accounting.service import AccountingService
from travelos.core.config import get_settings
from travelos.core.db import build_engine, build_session_factory, session_scope


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run mock accounting exports")
    parser.add_argument("--owner-user-id", required=True)
    parser.add_argument("--period", required=True, help="YYYY-MM")
    parser.add_argument("--kind", choices=("monthly_pack", "tally", "zoho"), default="monthly_pack")
    parser.add_argument("--mock-exporter", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    exporter = workbook(enabled=args.mock_exporter)
    owner_id = UUID(args.owner_user_id)
    settings = get_settings()
    factory = build_session_factory(
        build_engine(settings.effective_database_url, connect_timeout=3)
    )
    with session_scope(factory) as db:
        service = AccountingService(db)
        pack = service.export_period(
            args.kind,
            args.period,
            exporter=exporter,
            created_by=owner_id,
        )
        recon = service.reconciliation(
            args.period,
            exporter=exporter,
            created_by=owner_id,
        )
    print(f"pack={pack.external_ref} reconciliation={recon.external_ref}")
    return 0


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    raise SystemExit(main())
