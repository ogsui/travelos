"""Expected shadow-run domain errors."""

from __future__ import annotations

from travelos.core.errors import TravelOSError


class ShadowError(TravelOSError):
    """Base class for shadow-run workflow errors."""


class ShadowNotFoundError(ShadowError):
    """A shadow intake, report or sign-off record is missing for this tenant."""


class ShadowValidationError(ShadowError):
    """A shadow intake, feedback row, report request or sign-off is malformed."""


class ShadowConflictError(ShadowError):
    """The shadow-run state conflicts with the requested change."""


class ShadowModeError(ShadowError):
    """Shadow-run operations are allowed only in MODE=shadow."""


class ShadowChecklistIncompleteError(ShadowError):
    """A go decision was requested while a required checklist gate is unmet."""


class ShadowPermissionError(ShadowError):
    """The caller's role cannot perform this shadow-run action."""


__all__ = [
    "ShadowChecklistIncompleteError",
    "ShadowConflictError",
    "ShadowError",
    "ShadowModeError",
    "ShadowNotFoundError",
    "ShadowPermissionError",
    "ShadowValidationError",
]
