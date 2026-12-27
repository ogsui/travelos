"""Deterministic Markdown API reference generated from the FastAPI OpenAPI schema."""

from __future__ import annotations

import argparse
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from travelos import __version__
from travelos.core.config import Settings

DEFAULT_OUTPUT = Path("docs/API_REFERENCE.md")


def _schema_name(schema: Mapping[str, Any]) -> str:
    if "$ref" in schema:
        return str(schema["$ref"]).rsplit("/", 1)[-1]
    kind = schema.get("type")
    if kind == "array":
        inner = schema.get("items", {})
        return f"array[{_schema_name(inner)}]" if isinstance(inner, Mapping) else "array"
    if kind == "object":
        return "object"
    return str(kind or "any")


def _request_body(operation: Mapping[str, Any]) -> str:
    body = operation.get("requestBody")
    if not isinstance(body, Mapping):
        return "-"
    content = body.get("content", {})
    for media, detail in content.items():
        if isinstance(detail, Mapping):
            return f"{media} `{_schema_name(detail.get('schema', {}))}`"
    return "-"


def _responses(operation: Mapping[str, Any]) -> str:
    rows: list[str] = []
    for code, detail in sorted(operation.get("responses", {}).items()):
        if not isinstance(detail, Mapping):
            continue
        content = detail.get("content", {})
        schema_name = "-"
        for _media, media_detail in content.items():
            if isinstance(media_detail, Mapping):
                schema_name = _schema_name(media_detail.get("schema", {}))
                break
        rows.append(f"`{code}` {schema_name}")
    return ", ".join(rows) or "-"


def _parameters(operation: Mapping[str, Any]) -> str:
    params = operation.get("parameters", [])
    names = [
        f"`{param.get('name', '?')}` ({param.get('in', '?')})"
        for param in params
        if isinstance(param, Mapping)
    ]
    return ", ".join(sorted(names)) or "-"


def render_api_reference() -> str:
    """Render every documented operation from ``create_app().openapi()``."""

    from travelos.api.app import create_app

    schema = create_app(Settings(_env_file=None)).openapi()
    info = schema.get("info", {})
    lines = [
        "# TravelOS API reference",
        "",
        "Generated from `create_app().openapi()` by `travelos api-reference`. "
        "Do not edit by hand; run `travelos api-reference --check` in CI to keep it current.",
        "",
        f"Service: **{info.get('title', 'TravelOS')}** · Version: "
        f"**{info.get('version', __version__)}** · Paths: **{len(schema.get('paths', {}))}**",
        "",
        "Authentication: `POST /auth/login` returns an access token; send it as "
        "`Authorization: Bearer <token>` on protected routes. Every route is tenant-scoped "
        "and governed by `docs/05_APPROVAL_MATRIX.md` and kill switches defaulting OFF.",
        "",
    ]

    grouped: dict[str, list[tuple[str, str, Mapping[str, Any]]]] = {}
    for path, operations in sorted(schema.get("paths", {}).items()):
        for method, operation in sorted(operations.items()):
            if not isinstance(operation, Mapping):
                continue
            tags = operation.get("tags") or ["general"]
            tag = str(tags[0])
            grouped.setdefault(tag, []).append((method.upper(), path, operation))

    for tag in sorted(grouped):
        lines.extend(
            [
                f"## {tag}",
                "",
                "| Method | Path | Summary | Parameters | Request | Responses |",
                "|---|---|---|---|---|---|",
            ]
        )
        for method, path, operation in sorted(grouped[tag], key=lambda item: (item[1], item[0])):
            summary = str(operation.get("summary", "")).replace("|", "\\|")
            lines.append(
                f"| {method} | `{path}` | {summary} | {_parameters(operation)} | "
                f"{_request_body(operation)} | {_responses(operation)} |"
            )
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--check", action="store_true", help="Fail if the file is stale or missing")
    args = parser.parse_args(argv)

    rendered = render_api_reference()
    path: Path = args.output
    if args.check:
        existing = path.read_text(encoding="utf-8") if path.is_file() else None
        if existing != rendered:
            print(f"API reference is stale: run `travelos api-reference` to update {path}")
            return 1
        print(f"API reference is current: {path}")
        return 0
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(rendered, encoding="utf-8")
    print(f"Wrote {path}")
    return 0


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    raise SystemExit(main())
