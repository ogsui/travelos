"""Workbook port: mock-only and fail-closed."""

from __future__ import annotations

import pytest

from travelos.accounting.adapters import (
    MockWorkbook,
    WorkbookConfigError,
    workbook,
)


def test_workbook_fails_closed_without_owner_layout() -> None:
    with pytest.raises(WorkbookConfigError, match="NEEDS_CONFIG"):
        workbook(enabled=False)


def test_mock_workbook_is_idempotent_and_never_writes_a_file() -> None:
    adapter = workbook(enabled=True)
    rows = [{"column": "series", "value": "SYNTHETIC"}]
    first = adapter.write("invoice", "invoice-abc12345", rows)
    replay = adapter.write("invoice", "invoice-abc12345", rows)
    assert first == replay
    assert len(adapter.writes) == 1
    assert isinstance(adapter, MockWorkbook)
