"""Workbook port with a deterministic mock and fail-closed configuration.

The owner has not supplied the master Excel/tax workbook, Tally/Zoho format
specs or accountant sign-off. `TODO(owner)`: exact layout/column order, tax
sheet formulas, export filenames and delimiters, and who approves each format.
No file is written and no real accounting system is contacted.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol


class WorkbookConfigError(RuntimeError):
    """Owner layout approval is missing; fail closed."""


@dataclass(frozen=True, slots=True)
class WorkbookCall:
    kind: str
    key: str
    rows: tuple[Mapping[str, object], ...]


class WorkbookPort(Protocol):
    @property
    def writes(self) -> tuple[WorkbookCall, ...]: ...

    def write(self, kind: str, key: str, rows: Sequence[Mapping[str, object]]) -> str: ...


class MockWorkbook:
    name = "mock"

    def __init__(self) -> None:
        self._writes: dict[str, WorkbookCall] = {}

    @property
    def writes(self) -> tuple[WorkbookCall, ...]:
        return tuple(self._writes.values())

    def write(self, kind: str, key: str, rows: Sequence[Mapping[str, object]]) -> str:
        if not kind.strip() or len(key) < 8:
            raise ValueError("a workbook write needs a kind and a key")
        if key not in self._writes:
            self._writes[key] = WorkbookCall(
                kind=kind, key=key, rows=tuple(dict(row) for row in rows)
            )
        return f"mock-workbook:{key}"


def workbook(enabled: bool) -> WorkbookPort:
    if not enabled:
        raise WorkbookConfigError(
            "NEEDS_CONFIG: the owner's master workbook, Tally/Zoho format specs "
            "and accountant sign-off are required before a real export can run"
        )
    return MockWorkbook()
