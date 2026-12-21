"""Repository secret and PII scanner.

Scans only git-tracked files so a local, untracked ``.env`` is never read.
A tracked ``.env`` path is reported without opening it. Findings include the
path, line and kind only: the matched value is never printed or stored.

The patterns are deliberately high-confidence. Generic "looks random" or
"looks like a key=value" heuristics create noise that hides real findings; the
redaction filter and dependency checks cover the rest. Synthetic fixtures use
obviously fake domains, ``90000...``/``00000...`` phone numbers and
``F700...`` passport numbers, which are explicitly allowed.
"""

from __future__ import annotations

import argparse
import re
import subprocess
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

SKIP_DIR_PARTS = frozenset(
    {
        ".git",
        ".venv",
        ".next",
        "__pycache__",
        "coverage",
        "dist",
        "node_modules",
        "results",
        "runs",
    }
)
_ALLOWED_EMAIL_DOMAINS = frozenset({"example.com", "example.net", "example.org"})
_ALLOWED_EMAIL_SUFFIXES = (
    ".example.com",
    ".example.net",
    ".example.org",
    ".test",
    ".invalid",
    ".localhost",
    ".example",
    ".local",
)
_SYNTHETIC_PHONES = frozenset({"9876543210", "9999988888", "9111122222", "9777766666"})
_SYNTHETIC_PASSPORTS = frozenset({"M1234567", "M7654321"})

_SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("aws_access_key_id", re.compile(r"(?<![A-Z0-9])AKIA[0-9A-Z]{16}(?![A-Z0-9])")),
    ("github_token", re.compile(r"(?<![A-Za-z0-9_])gh[pousr]_[A-Za-z0-9]{20,}")),
    ("stripe_secret_key", re.compile(r"(?<![A-Za-z0-9_])[sr]k_live_[0-9A-Za-z]{16,}")),
    ("google_api_key", re.compile(r"(?<![A-Za-z0-9_])AIza[0-9A-Za-z_-]{35}")),
    ("slack_token", re.compile(r"(?<![A-Za-z0-9_])xox[baprs]-[0-9A-Za-z-]{10,}")),
    (
        "private_key",
        re.compile("-----BEGIN " + r"[A-Z ]*PRIVATE KEY-----"),
    ),
)
_EMAIL_PATTERN = re.compile(
    r"(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}(?![A-Za-z0-9.-])"
)
# The lookarounds exclude hex characters so a 10-digit run inside a SHA-256
# digest is never mistaken for a phone number.
_PHONE_PATTERN = re.compile(
    r"(?<![0-9A-Fa-f])(?:\+?91[\s.-]?|0)?[6-9]\d{4}[\s.-]?\d{5}(?![0-9A-Fa-f])"
)
_PASSPORT_PATTERN = re.compile(r"(?<![A-Za-z0-9])[A-PR-WY][1-9]\d{6}(?![A-Za-z0-9])")


@dataclass(frozen=True, slots=True)
class Finding:
    path: str
    line: int
    kind: str

    def __str__(self) -> str:
        return f"{self.path}:{self.line}: {self.kind}"


def _is_env_path(path: str) -> bool:
    name = path.replace("\\", "/").rsplit("/", 1)[-1]
    if name == ".env.example" or name.endswith(".env.example"):
        return False
    return name == ".env" or name.startswith(".env.")


def _skipped(path: str) -> bool:
    parts = path.replace("\\", "/").split("/")
    return any(part in SKIP_DIR_PARTS for part in parts)


def _email_allowed(email: str) -> bool:
    domain = email.rsplit("@", 1)[-1].lower().rstrip(".")
    if domain in _ALLOWED_EMAIL_DOMAINS:
        return True
    return domain.endswith(_ALLOWED_EMAIL_SUFFIXES)


def _phone_allowed(raw: str) -> bool:
    digits = re.sub(r"\D", "", raw)
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    if len(digits) != 10:
        return False
    return digits.startswith("90000") or digits.startswith("00000") or digits in _SYNTHETIC_PHONES


def _passport_allowed(raw: str) -> bool:
    return raw.startswith("F700") or raw in _SYNTHETIC_PASSPORTS


def scan_text(text: str, *, path: str) -> list[Finding]:
    """Return findings for one text blob, without ever recording values."""

    findings: list[Finding] = []
    if _is_env_path(path):
        return [Finding(path=path, line=1, kind="env_file_tracked")]

    for line_number, line in enumerate(text.splitlines(), start=1):
        for kind, pattern in _SECRET_PATTERNS:
            if pattern.search(line):
                findings.append(Finding(path=path, line=line_number, kind=kind))
        for match in _EMAIL_PATTERN.finditer(line):
            if not _email_allowed(match.group(0)):
                findings.append(Finding(path=path, line=line_number, kind="email"))
        for match in _PHONE_PATTERN.finditer(line):
            if not _phone_allowed(match.group(0)):
                findings.append(Finding(path=path, line=line_number, kind="phone"))
        for match in _PASSPORT_PATTERN.finditer(line):
            if not _passport_allowed(match.group(0)):
                findings.append(Finding(path=path, line=line_number, kind="passport"))
    return findings


def _read_text(path: Path) -> str | None:
    try:
        raw = path.read_bytes()
    except OSError:
        return None
    if b"\x00" in raw:
        return None
    return raw.decode("utf-8", errors="replace")


def scan_paths(root: Path, paths: Iterable[str]) -> list[Finding]:
    findings: list[Finding] = []
    for relative in sorted(set(paths)):
        if _skipped(relative):
            continue
        full = root / relative
        if _is_env_path(relative):
            findings.append(Finding(path=relative, line=1, kind="env_file_tracked"))
            continue
        if not full.is_file():
            continue
        text = _read_text(full)
        if text is None:
            continue
        findings.extend(scan_text(text, path=relative))
    return findings


def _tracked_files(root: Path) -> list[str] | None:
    try:
        completed = subprocess.run(
            ["git", "-C", str(root), "ls-files", "-z"],
            check=True,
            capture_output=True,
            timeout=60,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    entries = completed.stdout.decode("utf-8", errors="replace").split("\x00")
    return [entry.replace("\\", "/") for entry in entries if entry]


def _walk_files(root: Path) -> list[str]:
    collected: list[str] = []
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        relative = path.relative_to(root).as_posix()
        if not _skipped(relative):
            collected.append(relative)
    return sorted(collected)


def scan_repository(root: Path) -> list[Finding]:
    """Scan git-tracked files (or a directory tree when git is unavailable)."""

    tracked = _tracked_files(root)
    paths = tracked if tracked is not None else _walk_files(root)
    return scan_paths(root, paths)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Scan tracked files for secrets and PII.")
    parser.add_argument("--root", type=Path, default=Path("."))
    args = parser.parse_args(argv)
    findings = scan_repository(args.root.resolve())
    for finding in findings:
        print(str(finding))
    if findings:
        print(f"{len(findings)} finding(s)")
        return 1
    print("no secrets or PII findings")
    return 0


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    raise SystemExit(main())


__all__ = [
    "Finding",
    "main",
    "scan_paths",
    "scan_repository",
    "scan_text",
]
