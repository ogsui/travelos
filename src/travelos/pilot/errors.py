"""Typed errors for live pilot readiness and staged enablement."""

from __future__ import annotations


class PilotError(Exception):
    """Base class for pilot enablement failures."""


class PilotValidationError(PilotError):
    """Evidence, scope or channel-stage input is missing or invalid."""


class PilotPermissionError(PilotError):
    """Actor is not an owner."""


class PilotConflictError(PilotError):
    """Requested channel stage is out of order or repeats a conflicting state."""


class PilotReadinessError(PilotError):
    """Live startup refused because a go-live checklist gate is missing."""

    def __init__(self, missing: tuple[str, ...]) -> None:
        self.missing = missing
        super().__init__("MODE=live refused: go-live checklist incomplete: " + ", ".join(missing))
