"""Expected privacy-workflow domain errors."""

from __future__ import annotations

from travelos.core.errors import TravelOSError


class PrivacyError(TravelOSError):
    """Base class for privacy workflow errors."""


class PrivacyNotFoundError(PrivacyError):
    """A customer, approval or erasure record is missing for this tenant."""


class PrivacyValidationError(PrivacyError):
    """A privacy request or approval proposal is malformed."""


class PrivacyConflictError(PrivacyError):
    """The approval, snapshot or customer state no longer matches."""


class PrivacyConfigError(PrivacyError):
    """Owner-supplied retention configuration is missing; fail closed."""


class PrivacyPermissionError(PrivacyError):
    """The caller's role cannot perform this privacy action."""


__all__ = [
    "PrivacyConfigError",
    "PrivacyConflictError",
    "PrivacyError",
    "PrivacyNotFoundError",
    "PrivacyPermissionError",
    "PrivacyValidationError",
]
