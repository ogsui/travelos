"""Secret and PII scanner behaviour (task 038).

Synthetic sample secrets are assembled at runtime so this test file itself
does not trip the repository scanner.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from travelos.security import scan
from travelos.security.scan import Finding, scan_paths, scan_repository, scan_text


@pytest.mark.parametrize(
    "sample",
    [
        "AKIA" + "ABCDEFGHIJKLMNOP",
        "ghp_" + "a" * 24,
        "sk_" + "live_" + "a" * 20,
        "AIza" + "a" * 35,
        "xoxb-" + "a" * 12,
        "-----BEGIN " + "RSA PRIVATE KEY-----",
    ],
)
def test_high_confidence_secret_patterns_are_detected(sample: str) -> None:
    findings = scan_text(f"value = {sample}\n", path="src/example.py")

    assert len(findings) == 1
    assert findings[0].path == "src/example.py"
    assert findings[0].line == 1
    assert sample not in str(findings[0])


def test_real_looking_pii_is_detected_without_recording_values() -> None:
    email = "person@" + "real-company.in"
    phone = "+91" + "98765" + "43211"
    passport = "M" + "1234568"
    text = f"contact {email} phone {phone} passport {passport}\n"

    findings = scan_text(text, path="notes.txt")

    kinds = [finding.kind for finding in findings]
    assert kinds.count("email") == 1
    assert kinds.count("phone") == 1
    assert kinds.count("passport") == 1
    for finding in findings:
        rendered = str(finding)
        assert email not in rendered
        assert phone not in rendered
        assert passport not in rendered


def test_synthetic_fixtures_are_allowed() -> None:
    digest = "sha256 " + ("0123456789abcdef" * 4)
    text = (
        "holder@example.test other@example.com team@sub.example.org "
        "phone +919000012345 9000000001 9876543210 "
        "passport F7000123 M1234567 "
        f"{digest}\n"
    )

    assert scan_text(text, path="data/synthetic.jsonl") == []


def test_phone_pattern_does_not_match_hex_digests() -> None:
    digest = "0123456789abcdef" * 4
    assert scan_text(f"hash={digest}\n", path="data/hash.txt") == []


def test_env_path_is_reported_without_being_read(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("AKIA" + "ABCDEFGHIJKLMNOP" + "\n", encoding="utf-8")

    findings = scan_paths(tmp_path, [".env", "src/clean.py"])

    assert findings == [Finding(path=".env", line=1, kind="env_file_tracked")]
    assert ".env.example" not in {finding.path for finding in findings}
    assert scan_text("anything", path=".env.example") == []


def test_scan_paths_skips_generated_and_dependency_directories(tmp_path: Path) -> None:
    for relative in (
        "node_modules/pkg/index.js",
        ".venv/lib/site.py",
        "web/dashboard/.next/build.js",
        "results/run.json",
    ):
        target = tmp_path / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("AKIA" + "ABCDEFGHIJKLMNOP", encoding="utf-8")
    clean = tmp_path / "src" / "clean.py"
    clean.parent.mkdir(parents=True)
    clean.write_text("print('synthetic clean file')\n", encoding="utf-8")

    assert (
        scan_paths(
            tmp_path,
            [
                "node_modules/pkg/index.js",
                ".venv/lib/site.py",
                "web/dashboard/.next/build.js",
                "results/run.json",
                "src/clean.py",
            ],
        )
        == []
    )


def test_scan_repository_falls_back_to_walking_without_git(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    clean = tmp_path / "src" / "clean.py"
    clean.parent.mkdir(parents=True)
    clean.write_text("print('synthetic clean file')\n", encoding="utf-8")
    leak = tmp_path / "src" / "leak.py"
    leak.write_text("email = 'person@" + "real-company.in'\n", encoding="utf-8")
    monkeypatch.setattr(scan, "_tracked_files", lambda root: None)

    findings = scan_repository(tmp_path)

    assert [(finding.path, finding.kind) for finding in findings] == [("src/leak.py", "email")]


def test_main_returns_one_on_findings_and_zero_when_clean(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    clean_dir = tmp_path / "clean"
    clean_dir.mkdir()
    (clean_dir / "readme.txt").write_text("synthetic clean text\n", encoding="utf-8")
    dirty_dir = tmp_path / "dirty"
    dirty_dir.mkdir()
    (dirty_dir / "notes.txt").write_text("person@" + "real-company.in\n", encoding="utf-8")
    monkeypatch.setattr(scan, "_tracked_files", lambda root: None)

    assert scan.main(["--root", str(clean_dir)]) == 0
    assert "no secrets or PII findings" in capsys.readouterr().out
    assert scan.main(["--root", str(dirty_dir)]) == 1
    output = capsys.readouterr().out
    assert "notes.txt:1: email" in output
    assert "real-company.in" not in output
