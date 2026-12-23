"""Installable command-line entry point for TravelOS (`travelos`)."""

from __future__ import annotations

import argparse
import inspect
from collections.abc import Sequence
from typing import Any

from travelos import __version__


def _serve(args: argparse.Namespace) -> int:
    import uvicorn

    if args.reload:
        uvicorn.run(
            "travelos.api.app:create_app",
            factory=True,
            host=args.host,
            port=args.port,
            reload=True,
        )
    else:
        from travelos.api.app import create_app

        uvicorn.run(create_app(), host=args.host, port=args.port)
    return 0


def _delegate(module: str, argv: Sequence[str]) -> int:
    import importlib

    target = importlib.import_module(module)
    parameters = inspect.signature(target.main).parameters
    if not parameters:
        if argv:
            raise ValueError(f"{module}.main() takes no arguments; got {list(argv)!r}")
        return int(target.main())
    return int(target.main(list(argv)))


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="travelos",
        description="TravelOS — AI-assisted operating system for a travel agency. "
        "Development uses MODE=test and synthetic data only.",
    )
    parser.add_argument("--version", action="version", version=f"travelos {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    serve = sub.add_parser("serve", help="Run the FastAPI application with uvicorn")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument("--reload", action="store_true", help="Enable uvicorn reload (development)")
    serve.set_defaults(handler=_serve)

    simple: dict[str, tuple[str, str]] = {
        "seed": ("Synthetic fixtures and autonomy policies", "travelos.admin.seed"),
        "create-user": ("Create a local login (test mode only)", "travelos.admin.create_user"),
        "eval": ("Run the eval gate table", "travelos.eval.runner"),
        "security-scan": ("Scan tracked files for secrets and PII", "travelos.security.scan"),
        "encryption-check": ("Verify encrypted columns", "travelos.security.encryption_check"),
        "red-team": ("Run the synthetic red-team suite", "travelos.security.red_team"),
        "privacy-retention": ("Run configured retention purge", "travelos.privacy.cli"),
        "shadow-compare": ("Compare synthetic staff quotes to a replay", "travelos.shadow.cli"),
        "replay": ("Generate synthetic quote PDFs", "travelos.replay.cli"),
        "ops-check": ("Run mock operations rehearsals", "travelos.observability.cli"),
        "manager-run": ("Run read-only manager sweep", "travelos.manager.cli"),
        "analytics-digest": ("Build a traced weekly digest", "travelos.analytics.digest_cli"),
        "seo-refresh": ("Create SEO refresh review tasks", "travelos.seo.cli"),
    }
    for name, (help_text, module) in simple.items():
        command = sub.add_parser(name, help=help_text, add_help=False)
        command.add_argument("extra", nargs=argparse.REMAINDER)
        command.set_defaults(handler=lambda args, m=module: _delegate(m, args.extra))
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    handler: Any = args.handler
    return int(handler(args))


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    raise SystemExit(main())
