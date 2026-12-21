"""Retention purge for messages, traveller PII and analytics records.

No retention period is defaulted. Every category requires an explicit
owner-supplied number of days; if any of the three is missing, ``purge`` fails
closed with ``PrivacyConfigError`` before touching the database.

* Messages older than the message period are deleted.
* Traveller personal fields on rows not updated within the traveller period are
  cleared (the traveller row itself remains for booking history).
* Stored analytics digests and recommendations older than the analytics period
  are deleted.

One audit row with aggregate counts and cutoffs is written when anything was
touched. No PII enters the audit row.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, cast
from uuid import UUID

from sqlalchemy import delete, or_, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session

from travelos.analytics.models import AnalyticsDigest, AnalyticsRecommendation
from travelos.channels.models import Message
from travelos.core.audit import Actor, AuditWriter
from travelos.core.clock import Clock, SystemClock
from travelos.core.config import Settings
from travelos.crm.models import Traveller
from travelos.privacy.errors import PrivacyConfigError

_MISSING_NAMES = (
    ("message_days", "RETENTION_MESSAGE_DAYS"),
    ("traveller_days", "RETENTION_TRAVELLER_DAYS"),
    ("analytics_days", "RETENTION_ANALYTICS_DAYS"),
)


@dataclass(frozen=True, slots=True)
class RetentionReport:
    messages_deleted: int
    travellers_anonymised: int
    analytics_digests_deleted: int
    analytics_recommendations_deleted: int
    message_cutoff: datetime
    traveller_cutoff: datetime
    analytics_cutoff: datetime
    message_days: int
    traveller_days: int
    analytics_days: int

    @property
    def total_touched(self) -> int:
        return (
            self.messages_deleted
            + self.travellers_anonymised
            + self.analytics_digests_deleted
            + self.analytics_recommendations_deleted
        )


class RetentionService:
    def __init__(
        self,
        *,
        message_days: int | None,
        traveller_days: int | None,
        analytics_days: int | None,
        clock: Clock | None = None,
        audit: AuditWriter | None = None,
    ) -> None:
        for name, value in (
            ("message_days", message_days),
            ("traveller_days", traveller_days),
            ("analytics_days", analytics_days),
        ):
            if value is not None and value < 1:
                raise ValueError(f"{name} must be at least 1")
        self._message_days = message_days
        self._traveller_days = traveller_days
        self._analytics_days = analytics_days
        self._clock = clock or SystemClock()
        self._audit = audit or AuditWriter()

    @classmethod
    def from_settings(
        cls,
        settings: Settings,
        *,
        clock: Clock | None = None,
        audit: AuditWriter | None = None,
    ) -> RetentionService:
        return cls(
            message_days=settings.retention_message_days,
            traveller_days=settings.retention_traveller_days,
            analytics_days=settings.retention_analytics_days,
            clock=clock,
            audit=audit,
        )

    def _require_config(self) -> tuple[int, int, int]:
        values = {
            "message_days": self._message_days,
            "traveller_days": self._traveller_days,
            "analytics_days": self._analytics_days,
        }
        missing = [env for name, env in _MISSING_NAMES if values[name] is None]
        if missing:
            raise PrivacyConfigError("retention periods are not configured: " + ", ".join(missing))
        message_days = self._message_days
        traveller_days = self._traveller_days
        analytics_days = self._analytics_days
        assert message_days is not None
        assert traveller_days is not None
        assert analytics_days is not None
        return message_days, traveller_days, analytics_days

    def ensure_configured(self) -> tuple[int, int, int]:
        """Validate owner-supplied retention periods without touching the DB."""

        return self._require_config()

    def purge(self, db: Session, *, tenant_id: UUID | None = None) -> RetentionReport:
        message_days, traveller_days, analytics_days = self.ensure_configured()
        now = self._clock.now()
        message_cutoff = now - timedelta(days=message_days)
        traveller_cutoff = now - timedelta(days=traveller_days)
        analytics_cutoff = now - timedelta(days=analytics_days)

        message_stmt = delete(Message).where(Message.occurred_at < message_cutoff)
        if tenant_id is not None:
            message_stmt = message_stmt.where(Message.tenant_id == tenant_id)
        messages_deleted = _rowcount(db.execute(message_stmt))

        pii_present = or_(
            Traveller.full_name_as_passport.is_not(None),
            Traveller.dob.is_not(None),
            Traveller.gender.is_not(None),
            Traveller.passport_no.is_not(None),
            Traveller.passport_expiry.is_not(None),
            Traveller.nationality.is_not(None),
            Traveller.meal_pref.is_not(None),
            Traveller.seat_pref.is_not(None),
            Traveller.is_minor.is_(True),
        )
        traveller_stmt = (
            update(Traveller)
            .where(Traveller.updated_at < traveller_cutoff, pii_present)
            .values(
                full_name_as_passport=None,
                dob=None,
                gender=None,
                passport_no=None,
                passport_expiry=None,
                nationality=None,
                is_minor=False,
                meal_pref=None,
                seat_pref=None,
            )
        )
        if tenant_id is not None:
            traveller_stmt = traveller_stmt.where(Traveller.tenant_id == tenant_id)
        travellers_anonymised = _rowcount(db.execute(traveller_stmt))

        digest_stmt = delete(AnalyticsDigest).where(AnalyticsDigest.created_at < analytics_cutoff)
        if tenant_id is not None:
            digest_stmt = digest_stmt.where(AnalyticsDigest.tenant_id == tenant_id)
        digests_deleted = _rowcount(db.execute(digest_stmt))

        recommendation_stmt = delete(AnalyticsRecommendation).where(
            AnalyticsRecommendation.created_at < analytics_cutoff
        )
        if tenant_id is not None:
            recommendation_stmt = recommendation_stmt.where(
                AnalyticsRecommendation.tenant_id == tenant_id
            )
        recommendations_deleted = _rowcount(db.execute(recommendation_stmt))

        report = RetentionReport(
            messages_deleted=messages_deleted,
            travellers_anonymised=travellers_anonymised,
            analytics_digests_deleted=digests_deleted,
            analytics_recommendations_deleted=recommendations_deleted,
            message_cutoff=message_cutoff,
            traveller_cutoff=traveller_cutoff,
            analytics_cutoff=analytics_cutoff,
            message_days=message_days,
            traveller_days=traveller_days,
            analytics_days=analytics_days,
        )
        if report.total_touched:
            self._audit.record(
                db,
                action="privacy.retention_purged",
                actor=Actor.system(),
                subject_type="retention",
                after={
                    "messages_deleted": report.messages_deleted,
                    "travellers_anonymised": report.travellers_anonymised,
                    "analytics_digests_deleted": report.analytics_digests_deleted,
                    "analytics_recommendations_deleted": report.analytics_recommendations_deleted,
                    "message_cutoff": report.message_cutoff.isoformat(),
                    "traveller_cutoff": report.traveller_cutoff.isoformat(),
                    "analytics_cutoff": report.analytics_cutoff.isoformat(),
                    "message_days": report.message_days,
                    "traveller_days": report.traveller_days,
                    "analytics_days": report.analytics_days,
                    "tenant_id": str(tenant_id) if tenant_id is not None else None,
                },
            )
        return report


def _rowcount(result: Any) -> int:
    return int(cast(CursorResult[Any], result).rowcount or 0)


__all__ = ["RetentionReport", "RetentionService"]
