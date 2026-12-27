"""Package distribution, resource lookup and public CLI invariants."""

from __future__ import annotations

import json
import sysconfig
import tomllib
from pathlib import Path

import pytest

from travelos import __version__, __version_name__, resource_dir, resource_path
from travelos.cli import main as cli_main

ROOT = Path(__file__).resolve().parents[2]


def test_package_metadata_is_distributable() -> None:
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    project = pyproject["project"]
    assert project["name"] == "travelos"
    assert __version__ == "0.0.1"
    assert __version_name__ == "Blueprint"
    assert project["version"] == __version__
    assert project["license"] == "MIT"
    assert "LICENSE" in project["license-files"]
    assert "Programming Language :: Python :: 3.12" in project["classifiers"]
    assert "Framework :: FastAPI" in project["classifiers"]
    assert project["urls"]["Homepage"].startswith("https://")
    assert project["scripts"]["travelos"] == "travelos.cli:main"

    setuptools = pyproject["tool"]["setuptools"]
    assert setuptools["include-package-data"] is True
    data_files = {entry.replace("\\", "/") for entry in setuptools["data-files"]}
    assert "share/travelos/prompts" in data_files
    assert "share/travelos/prompts/schemas" in data_files
    assert "share/travelos/config" in data_files
    assert "share/travelos/data/eval" in data_files
    assert "share/travelos/data/synthetic" in data_files
    assert "share/travelos/migrations/versions" in data_files
    assert (ROOT / "src/travelos/py.typed").is_file()

    manifest = (ROOT / "MANIFEST.in").read_text(encoding="utf-8")
    for name in ("prompts", "config", "data", "migrations", "LICENSE"):
        assert name in manifest


def test_resource_path_rejects_traversal_and_absolute_paths() -> None:
    with pytest.raises(ValueError):
        resource_path("../.env")
    with pytest.raises(ValueError):
        resource_path("/etc/passwd")


def test_resource_path_prefers_cwd_override_then_installed_assets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workdir = tmp_path / "work"
    installed = tmp_path / "installed"
    (workdir / "prompts").mkdir(parents=True)
    (workdir / "prompts" / "inquiry_parser.md").write_text("owner override", encoding="utf-8")
    (installed / "share" / "travelos" / "prompts").mkdir(parents=True)
    (installed / "share" / "travelos" / "prompts" / "inquiry_parser.md").write_text(
        "packaged default", encoding="utf-8"
    )
    monkeypatch.chdir(workdir)
    monkeypatch.setattr(sysconfig, "get_path", lambda *_a, **_k: str(installed))

    assert (
        resource_path("prompts/inquiry_parser.md").read_text(encoding="utf-8") == "owner override"
    )
    assert resource_path("config/business_rules.yaml").is_file()
    missing = (workdir / "prompts" / "inquiry_parser.md").unlink()
    assert missing is None
    assert (
        resource_path("prompts/inquiry_parser.md").read_text(encoding="utf-8") == "packaged default"
    )


def test_resource_dir_prefers_complete_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workdir = tmp_path / "work"
    installed = tmp_path / "installed"
    (workdir / "data" / "eval" / "results").mkdir(parents=True)
    (installed / "share" / "travelos" / "data" / "eval").mkdir(parents=True)
    (installed / "share" / "travelos" / "data" / "eval" / "inquiry_gold.jsonl").write_text(
        "synthetic", encoding="utf-8"
    )
    monkeypatch.chdir(workdir)
    monkeypatch.setattr(sysconfig, "get_path", lambda *_a, **_k: str(installed))

    assert resource_dir("data/eval", "inquiry_gold.jsonl") == (
        installed / "share" / "travelos" / "data" / "eval"
    )


def test_public_cli_version_help_and_eval(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as version:
        cli_main(["--version"])
    assert version.value.code == 0
    version_out = capsys.readouterr().out
    assert __version__ in version_out
    assert __version_name__ in version_out

    with pytest.raises(SystemExit) as help_exit:
        cli_main(["--help"])
    assert help_exit.value.code == 0
    help_text = capsys.readouterr().out
    for command in (
        "serve",
        "seed",
        "create-user",
        "eval",
        "security-scan",
        "api-reference",
        "routes",
        "status",
        "sbom",
        "db-check",
        "smoke-set",
        "holdout-set",
    ):
        assert command in help_text

    assert cli_main(["eval"]) == 0
    output = capsys.readouterr().out
    assert "| Gate |" in output
    assert "not measured" in output


def test_cli_delegation_handles_zero_and_argv_entry_points(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import travelos.admin.seed as seed_module
    import travelos.eval.runner as runner_module
    from travelos.cli import _delegate

    called: list[object] = []
    monkeypatch.setattr(seed_module, "main", lambda: (called.append("seed"), 0)[1])
    monkeypatch.setattr(runner_module, "main", lambda argv: (called.append(tuple(argv)), 0)[1])

    assert _delegate("travelos.admin.seed", []) == 0
    assert _delegate("travelos.eval.runner", ["--prompts-dir", "prompts"]) == 0
    assert called == ["seed", ("--prompts-dir", "prompts")]
    with pytest.raises(ValueError, match="takes no arguments"):
        _delegate("travelos.admin.seed", ["unexpected"])


def test_public_cli_inspection_commands(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli_main(["routes"]) == 0
    routes = capsys.readouterr().out
    assert "/health" in routes
    assert "/pilot/status" in routes

    assert cli_main(["status"]) == 0
    status_text = capsys.readouterr().out
    assert "mode=test" in status_text
    assert __version__ in status_text
    assert __version_name__ in status_text
    assert "ENCRYPTION_KEY" not in status_text


def test_public_cli_rejects_unknown_command() -> None:
    with pytest.raises(SystemExit) as exc:
        cli_main(["unknown-command"])
    assert exc.value.code == 2


def test_package_json_metadata_is_valid() -> None:
    for app in ("dashboard", "site"):
        meta = json.loads((ROOT / "web" / app / "package.json").read_text(encoding="utf-8"))
        assert meta["license"] == "MIT"
        assert meta["version"] == __version__
