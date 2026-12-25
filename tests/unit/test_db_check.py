"""Unit tests for the database verification CLI."""

from __future__ import annotations

import pytest

from travelos.security import db_check
from travelos.security.encryption_check import EncryptionFinding


def test_db_check_cli_reports_success_and_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        db_check,
        "verify_database",
        lambda url: {
            "ok": True,
            "columns_checked": 18,
            "rows_checked": 8,
            "findings": (),
            "tables": 53,
        },
    )
    assert db_check.main(["--database-url", "postgresql+psycopg://example.test/db"]) == 0

    monkeypatch.setattr(
        db_check,
        "verify_database",
        lambda url: {
            "ok": False,
            "columns_checked": 18,
            "rows_checked": 0,
            "findings": (EncryptionFinding("users", "mfa_secret", "1", "missing_prefix"),),
            "tables": 53,
        },
    )
    assert db_check.main(["--database-url", "postgresql+psycopg://example.test/db"]) == 1
