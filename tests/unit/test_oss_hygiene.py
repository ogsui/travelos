"""Open-source hygiene invariants: licence metadata, community files and CI defaults."""

from __future__ import annotations

import json
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

COMMUNITY_FILES = (
    "LICENSE",
    "CONTRIBUTING.md",
    "CODE_OF_CONDUCT.md",
    "SECURITY.md",
    "CHANGELOG.md",
    ".github/dependabot.yml",
    ".github/PULL_REQUEST_TEMPLATE.md",
    ".github/ISSUE_TEMPLATE/bug_report.md",
    ".github/ISSUE_TEMPLATE/feature_request.md",
)


def test_required_open_source_files_exist() -> None:
    missing = [name for name in COMMUNITY_FILES if not (ROOT / name).is_file()]
    assert missing == []


def test_license_is_mit_everywhere() -> None:
    license_text = (ROOT / "LICENSE").read_text(encoding="utf-8")
    assert license_text.startswith("MIT License")
    assert "Copyright (c) 2026" in license_text

    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    project = pyproject["project"]
    declared = project.get("license")
    assert declared is not None
    if isinstance(declared, dict):
        assert declared.get("text") == "MIT"
    else:
        assert declared == "MIT"
    classifiers = project.get("classifiers", [])
    if classifiers:
        assert "License :: OSI Approved :: MIT License" in classifiers

    for app in ("dashboard", "site"):
        package = json.loads((ROOT / "web" / app / "package.json").read_text(encoding="utf-8"))
        assert package.get("license") == "MIT", app


def test_readme_links_to_community_files_and_current_status() -> None:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for name in ("CONTRIBUTING.md", "CODE_OF_CONDUCT.md", "SECURITY.md", "CHANGELOG.md"):
        assert name in readme
    assert "MIT" in readme
    assert "001" in readme and "040" in readme
    assert "Tasks 039" not in readme


def test_ci_uses_least_privilege_permissions() -> None:
    workflow = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    assert "permissions:" in workflow
    assert "contents: read" in workflow
    assert "write-all" not in workflow
    assert "pull_request:" in workflow


def test_secrets_are_ignored_and_example_is_present() -> None:
    gitignore = (ROOT / ".gitignore").read_text(encoding="utf-8")
    assert "\n.env\n" in gitignore
    example = (ROOT / ".env.example").read_text(encoding="utf-8")
    assert "MODE=test" in example
    assert "LIVE_CONFIRMED=no" in example
