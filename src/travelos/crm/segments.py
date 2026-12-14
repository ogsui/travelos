"""Segment and audience views built from booked facts plus consent filters.

No audience ever includes a contact without a valid consent for the channel and
purpose. Scoring itself is in crm/intelligence.py (pure and explainable).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from travelos.core.db import DEFAULT_TENANT_ID
from travelos.crm.consent import ConsentService
from travelos.crm.intelligence import RfmScores, is_reactivation, rfm_scores, segment_label
from travelos.crm.models import Contact, Customer
from travelos.inquiry.models import Inquiry
from travelos.quotes.records import QuoteRecord


@dataclass(frozen=True, slots=True)
class CustomerInsight:
    customer_id: UUID
    label: str
    scores: RfmScores
    last_booking: date | None
    total_paise: int
    currency: str

    def to_dict(self) -> dict[str, object]:
        return {
            "customer_id": str(self.customer_id),
            "label": self.label,
            "recency": self.scores.recency,
            "frequency": self.scores.frequency,
            "monetary": self.scores.monetary,
            "total": self.scores.total,
            "last_booking": self.last_booking.isoformat() if self.last_booking else None,
            "total_paise": self.total_paise,
            "currency": self.currency,
            "reasons": list(self.scores.reasons()),
        }


@dataclass(frozen=True, slots=True)
class AudienceEntry:
    customer_id: UUID
    contact_id: UUID
    label: str

    def to_dict(self) -> dict[str, object]:
        return {
            "customer_id": str(self.customer_id),
            "contact_id": str(self.contact_id),
            "label": self.label,
        }


class SegmentService:
    def __init__(self, db: Session, *, tenant_id: UUID = DEFAULT_TENANT_ID) -> None:
        self._db = db
        self._tenant_id = tenant_id

    def insights(self, *, now: datetime | None = None) -> tuple[CustomerInsight, ...]:
        instant = now or datetime.now(UTC)
        from travelos.booking.models import Booking

        customers = list(
            self._db.execute(
                select(Customer).where(
                    Customer.tenant_id == self._tenant_id,
                    Customer.merged_into_customer_id.is_(None),
                )
            ).scalars()
        )
        result: list[CustomerInsight] = []
        for customer in customers:
            moments = list(
                self._db.execute(
                    select(Booking.created_at)
                    .join(QuoteRecord, Booking.quote_id == QuoteRecord.id)
                    .join(Inquiry, QuoteRecord.inquiry_id == Inquiry.id)
                    .where(
                        Booking.tenant_id == self._tenant_id,
                        Inquiry.customer_id == customer.id,
                    )
                ).scalars()
            )
            last = max(moments).date() if moments else None
            recency_days = (instant.date() - last).days if last is not None else None
            scores = rfm_scores(
                recency_days=recency_days,
                bookings=len(moments),
                customer_paise=customer.lifetime_value_paise,
            )
            result.append(
                CustomerInsight(
                    customer_id=customer.id,
                    label=segment_label(scores),
                    scores=scores,
                    last_booking=last,
                    total_paise=customer.lifetime_value_paise,
                    currency=customer.lifetime_value_currency,
                )
            )
        return tuple(result)

    def audience(
        self,
        insights: tuple[CustomerInsight, ...],
        *,
        channel: str,
        purpose: str,
        label: str | None = None,
    ) -> tuple[AudienceEntry, ...]:
        """Consent-filter an audience; non-consented contacts never appear."""

        consents = ConsentService()
        entries: list[AudienceEntry] = []
        for insight in insights:
            if label is not None and insight.label != label:
                continue
            contacts = list(
                self._db.execute(
                    select(Contact).where(
                        Contact.tenant_id == self._tenant_id,
                        Contact.customer_id == insight.customer_id,
                        Contact.channel == channel,
                    )
                ).scalars()
            )
            for contact in contacts:
                if not consents.can_send(
                    self._db,
                    contact_id=contact.id,
                    channel=channel,
                    purpose=purpose,
                    tenant_id=self._tenant_id,
                ):
                    continue
                entries.append(
                    AudienceEntry(
                        customer_id=insight.customer_id,
                        contact_id=contact.id,
                        label=insight.label,
                    )
                )
        return tuple(entries)

    def reactivation(
        self,
        insights: tuple[CustomerInsight, ...],
        *,
        now: date,
        channel: str,
        purpose: str,
    ) -> tuple[AudienceEntry, ...]:
        due = tuple(
            insight
            for insight in insights
            if is_reactivation(last_booking=insight.last_booking, now=now)
        )
        return self.audience(due, channel=channel, purpose=purpose)


__all__ = ["AudienceEntry", "CustomerInsight", "SegmentService"]
