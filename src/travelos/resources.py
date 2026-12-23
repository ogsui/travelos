"""Locate packaged prompts, config, fixtures and migrations.

Resolution order:
1. an existing path relative to the current working directory (owner override),
2. the installed ``share/travelos`` data directory (wheel/sdist install),
3. the source checkout root (editable install / running from a Git clone).

Absolute paths are accepted by :func:`resolve_resource_path` for owner overrides,
but :func:`resource_path` only accepts safe relative paths.
"""

from __future__ import annotations

import sysconfig
from pathlib import Path

PACKAGED_DATA_DIR = Path("share") / "travelos"
_SOURCE_ROOT = Path(__file__).resolve().parents[2]


def _safe_relative(relative: str) -> Path:
    path = Path(relative)
    if (
        path.is_absolute()
        or relative.startswith(("/", "\\"))
        or (path.parts and path.parts[0].endswith(":"))
        or ".." in path.parts
    ):
        raise ValueError(f"resource path must be relative without '..': {relative!r}")
    return path


def resource_path(relative: str) -> Path:
    """Return the first existing location of a packaged resource, or raise."""

    clean = _safe_relative(relative)
    tried: list[Path] = []
    candidates = (
        Path.cwd() / clean,
        Path(sysconfig.get_path("data")) / PACKAGED_DATA_DIR / clean,
        _SOURCE_ROOT / clean,
    )
    for candidate in candidates:
        tried.append(candidate)
        if candidate.exists():
            return candidate
    raise FileNotFoundError(
        f"resource {relative!r} not found; tried: " + ", ".join(str(path) for path in tried)
    )


def in_source_checkout() -> bool:
    """True when running from a Git checkout, false for an installed wheel."""

    return (_SOURCE_ROOT / "tasks" / "INDEX.md").is_file()


def resource_dir(relative: str, marker: str) -> Path:
    """Return the first directory containing ``marker``, in override order."""

    clean = _safe_relative(relative)
    _safe_relative(marker)
    tried: list[Path] = []
    for candidate in (
        Path.cwd() / clean,
        Path(sysconfig.get_path("data")) / PACKAGED_DATA_DIR / clean,
        _SOURCE_ROOT / clean,
    ):
        tried.append(candidate)
        if (candidate / marker).is_file():
            return candidate
    raise FileNotFoundError(
        f"resource directory {relative!r} (marker {marker!r}) not found; tried: "
        + ", ".join(str(path) for path in tried)
    )


def default_resource(relative: str) -> Path:
    """Return a default path for a packaged resource, falling back to CWD-relative.

    An existing CWD-relative resource keeps its relative form so owner overrides
    and source-checkout tests behave identically; installed wheels resolve to
    the absolute packaged location instead.
    """

    clean = _safe_relative(relative)
    if (Path.cwd() / clean).exists():
        return clean
    try:
        return resource_path(relative)
    except FileNotFoundError:
        return clean


def resolve_resource_path(value: str | Path) -> Path:
    """Resolve an owner-supplied override or fall back to the packaged resource."""

    candidate = Path(value)
    if candidate.is_absolute() or candidate.exists():
        return candidate
    return resource_path(str(candidate))


__all__ = [
    "PACKAGED_DATA_DIR",
    "default_resource",
    "in_source_checkout",
    "resolve_resource_path",
    "resource_dir",
    "resource_path",
]
