"""Installable command-line entry point for TravelOS (`travelos`)."""

from __future__ import annotations

import argparse
import inspect
from collections.abc import Sequence
from typing import Any

from travelos import __version__, __version_name__

SIMPLE_COMMANDS: dict[str, tuple[str, str]] = {
    "seed": ("Synthetic fixtures and autonomy policies", "travelos.admin.seed"),
    "create-user": ("Create a local login (test mode only)", "travelos.admin.create_user"),
    "eval": ("Run the eval gate table", "travelos.eval.runner"),
    "smoke-set": (
        "Generate or verify the 240-case synthetic smoke set",
        "travelos.inquiry.smoke_set",
    ),
    "holdout-set": (
        "Generate or verify the 60 hand-written holdout",
        "travelos.inquiry.holdout_set",
    ),
    "reliability-check": ("Run synthetic failure-injection harness", "travelos.reliability"),
    "sbom": ("Generate or check a CycloneDX SBOM", "travelos.sbom"),
    "db-check": (
        "Verify migrations and encryption at rest on PostgreSQL",
        "travelos.security.db_check",
    ),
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


def _routes(_args: argparse.Namespace) -> int:
    from travelos.api.app import create_app
    from travelos.core.config import Settings

    schema = create_app(Settings(_env_file=None)).openapi()
    for path, operations in sorted(schema.get("paths", {}).items()):
        for method, operation in sorted(operations.items()):
            if isinstance(operation, dict):
                print(f"{method.upper():6} {path:60} {operation.get('summary', '')}")
    return 0


def _status(_args: argparse.Namespace) -> int:
    from travelos.core.config import get_settings

    settings = get_settings()
    print(f'travelos {__version__} "{__version_name__}"')
    print(f"mode={settings.mode.value} environment={settings.environment}")
    print(f"kill_switches={','.join(settings.kill_switches.enabled()) or 'none'}")
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="travelos",
        description="TravelOS — AI-assisted operating system for a travel agency. "
        "Development uses MODE=test and synthetic data only.",
    )
    parser.add_argument(
        "--version", action="version", version=f'travelos {__version__} "{__version_name__}"'
    )
    sub = parser.add_subparsers(dest="command", required=True)

    serve = sub.add_parser("serve", help="Run the FastAPI application with uvicorn")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument("--reload", action="store_true", help="Enable uvicorn reload (development)")
    serve.set_defaults(handler=_serve)

    sub.add_parser(
        "api-reference", help="Generate or check docs/API_REFERENCE.md (forwards --check/--output)"
    )
    sub.add_parser("routes", help="List documented API routes from OpenAPI")
    sub.add_parser("status", help="Print mode and enabled kill switches (no secrets)")
    for name, (help_text, _module) in SIMPLE_COMMANDS.items():
        sub.add_parser(name, help=help_text)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    import sys

    raw = list(sys.argv[1:] if argv is None else argv)
    parser = _parser()
    if not raw:
        parser.print_help()
        return 0
    command, rest = raw[0], raw[1:]

    if command in {"-h", "--help"}:
        parser.print_help()
        raise SystemExit(0)
    if command == "--version":
        print(f'travelos {__version__} "{__version_name__}"')
        raise SystemExit(0)
    if command == "serve":
        args = parser.parse_args(raw)
        handler: Any = args.handler
        return int(handler(args))
    if command == "api-reference":
        return _delegate("travelos.api_reference", rest)
    if command == "routes":
        return _routes(argparse.Namespace())
    if command == "status":
        return _status(argparse.Namespace())
    if command in SIMPLE_COMMANDS:
        module = SIMPLE_COMMANDS[command][1]
        if rest and rest[0] in {"-h", "--help"}:
            parser.parse_args([command, "-h"])
        return _delegate(module, rest)
    parser.error(f"invalid choice: {command!r}")


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    raise SystemExit(main())
