"""Integration test for the CI encryption + migration roundtrip verifier."""

from __future__ import annotations

import pytest
from sqlalchemy import inspect

from travelos.core.db import build_engine
from travelos.security import db_check
from travelos.security.db_check import verify_database


def test_verify_database_encrypts_rows_and_survives_migration_roundtrip(
    database_url: str,
) -> None:
    result = verify_database(database_url)

    assert result["ok"] is True
    assert result["columns_checked"] >= 18
    assert result["rows_checked"] >= 8
    assert result["findings"] == []
    assert result["migration_roundtrip"] is True

    engine = build_engine(database_url)
    try:
        assert len(inspect(engine).get_table_names()) > 40
    finally:
        engine.dispose()


def test_db_check_cli_runs_embedded_postgres(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert db_check.main([]) == 0
