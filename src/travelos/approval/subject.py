"""Read model for the subject behind an approval (task 017c1).

An approval row says *what* is being asked; the reviewer also needs *what it is
about*. This module rebuilds that subject from the append-only rows for a
``quote.send`` approval: the exact revision, its stored price calculation, the
recorded diff from the previous revision, the itinerary with the supplier's
uninterpreted fare rules, the extracted requirement with its confidence and
source spans, and the original inbound messages.

Everything here is read-only. It never re-prices, re-parses or re-renders: the
numbers shown are the ones that were stored and audited, so the reviewer sees
the same calculation the send gate will verify. A subject that cannot be
rebuilt exactly is refused rather than approximated.

The customer conversation (requirement and messages) is gated on ``crm:read``;
a role that may read approvals but not CRM still sees the quote and its price,
with ``context_visible`` false.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from travelos.approval.errors import SubjectUnavailableError
from travelos.approval.models import ApprovalRequest
from travelos.channels.models import Message
from travelos.core.money import Money
from travelos.inquiry.models import Inquiry, RequirementRow
from travelos.packages.records import ItineraryItemRecord, ItineraryRecord
from travelos.pricing.calculator import PriceResult
from travelos.pricing.store import PricingStore
from travelos.quotes.errors import QuoteError
from travelos.quotes.models import QuoteRevision, RevisionDiff
from travelos.quotes.records import QuoteRevisionRecord
from travelos.quotes.store import QuoteStore
from travelos.security.permissions import Permission, has_permission

MESSAGE_LIMIT = 10
QUOTE_SUBJECT = "quote"


class _View(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Span(_View):
    start: int
    end: int


class RequirementSubject(_View):
    """The latest stored extraction, with what it was unsure about."""

    version: int
    data: dict[str, Any]
    field_confidence: dict[str, float]
    source_spans: dict[str, list[Span]]
    missing_fields: list[dict[str, Any]]
    prompt_name: str | None
    prompt_version: int | None
    provider: str | None
    model: str | None
    created_at: datetime

    @classmethod
    def from_row(cls, row: RequirementRow) -> RequirementSubject:
        return cls(
            version=row.version,
            data=row.data,
            field_confidence={field: float(value) for field, value in row.field_confidence.items()},
            source_spans={
                field: [Span.model_validate(span) for span in spans]
                for field, spans in row.source_spans.items()
            },
            missing_fields=row.missing_fields,
            prompt_name=row.prompt_name,
            prompt_version=row.prompt_version,
            provider=row.provider,
            model=row.model,
            created_at=row.created_at,
        )


class MessageSubject(_View):
    id: UUID
    channel: str
    body: str
    occurred_at: datetime


class ItineraryItemSubject(_View):
    component_type: str
    supplier: str
    quantity: int
    unit_basis: str
    start_date: date
    end_date: date | None
    cost: Money
    fare_rules: dict[str, Any] | None


class ItinerarySubject(_View):
    itinerary_id: UUID
    trip_kind: str
    option_tier: str
    start_date: date
    end_date: date
    currency: str
    total_cost: Money
    party: dict[str, Any]
    occupancy: dict[str, Any]
    items: tuple[ItineraryItemSubject, ...]


class QuoteSubject(_View):
    quote_id: UUID
    state: str
    expires_at: datetime
    requested_revision: int | None
    revision: QuoteRevision
    requested_total: Money | None
    requested_total_matches: bool | None
    pricing: PriceResult
    diff: RevisionDiff | None
    itinerary: ItinerarySubject
    channel: str | None
    purpose: str | None


class ApprovalSubject(_View):
    approval_id: UUID
    action_type: str
    subject_type: str
    subject_id: UUID | None
    kind: Literal["quote", "unsupported"]
    unsupported_reason: str | None
    quote: QuoteSubject | None
    requirement: RequirementSubject | None
    messages: tuple[MessageSubject, ...] | None
    context_visible: bool


def requested_revision(proposed: Mapping[str, object]) -> int | None:
    """The revision the requester named, if it is a positive integer."""

    value = proposed.get("revision_number")
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value if value >= 1 else None


def requested_total(proposed: Mapping[str, object]) -> Money | None:
    """The total the requester named, only when it is exact and in a currency."""

    paise = proposed.get("total_paise")
    currency = proposed.get("currency")
    if isinstance(paise, bool) or not isinstance(paise, int) or paise < 0:
        return None
    if not isinstance(currency, str) or len(currency) != 3 or not currency.isupper():
        return None
    return Money(paise, currency)


def fare_rules_from(offer: Mapping[str, object]) -> dict[str, Any] | None:
    """The supplier's fare rules as stored, never interpreted into a policy."""

    rules = offer.get("fare_rules")
    if not isinstance(rules, dict) or not rules:
        return None
    return rules


class SubjectService:
    """Builds the review view for one approval. Read-only and tenant-scoped."""

    def __init__(self, db: Session, *, tenant_id: UUID, viewer_role: str) -> None:
        self._db = db
        self._tenant_id = tenant_id
        self._viewer_role = viewer_role

    def load(self, approval: ApprovalRequest) -> ApprovalSubject:
        context_visible = has_permission(self._viewer_role, Permission.CRM_READ)
        if approval.subject_type != QUOTE_SUBJECT or approval.subject_id is None:
            return ApprovalSubject(
                approval_id=approval.id,
                action_type=approval.action_type,
                subject_type=approval.subject_type,
                subject_id=approval.subject_id,
                kind="unsupported",
                unsupported_reason=(
                    "Only quote approvals have a review view so far; a "
                    f"{approval.subject_type} approval is reviewed on its own screen."
                ),
                quote=None,
                requirement=None,
                messages=None,
                context_visible=context_visible,
            )

        quote, inquiry = self._quote(approval)
        requirement: RequirementSubject | None = None
        messages: tuple[MessageSubject, ...] | None = None
        if context_visible:
            messages = ()
            if inquiry is not None:
                requirement = self._requirement(inquiry.id)
                if inquiry.conversation_id is not None:
                    messages = self._messages(inquiry.conversation_id)

        return ApprovalSubject(
            approval_id=approval.id,
            action_type=approval.action_type,
            subject_type=approval.subject_type,
            subject_id=approval.subject_id,
            kind="quote",
            unsupported_reason=None,
            quote=quote,
            requirement=requirement,
            messages=messages,
            context_visible=context_visible,
        )

    # ------------------------------------------------------------------

    def _quote(self, approval: ApprovalRequest) -> tuple[QuoteSubject, Inquiry | None]:
        quote_id = approval.subject_id
        if quote_id is None:
            raise SubjectUnavailableError(str(approval.id), "no subject id")

        try:
            view = QuoteStore(self._db, tenant_id=self._tenant_id).load(quote_id)
        except QuoteError as exc:
            raise SubjectUnavailableError(
                str(approval.id), "the quote behind this approval cannot be rebuilt"
            ) from exc
        number = requested_revision(approval.proposed)
        revision = (
            next((item for item in view.revisions if item.number == number), None)
            if number is not None
            else view.current
        )
        if revision is None:
            raise SubjectUnavailableError(
                str(approval.id), f"revision {number} is not in this quote"
            )

        row = (
            self._db.execute(
                select(QuoteRevisionRecord).where(
                    QuoteRevisionRecord.tenant_id == self._tenant_id,
                    QuoteRevisionRecord.quote_id == quote_id,
                    QuoteRevisionRecord.number == revision.number,
                )
            )
            .scalars()
            .first()
        )
        if row is None:
            raise SubjectUnavailableError(
                str(approval.id), f"revision {revision.number} has no stored row"
            )

        diff: RevisionDiff | None = None
        if row.diff_from_previous is not None:
            try:
                diff = RevisionDiff.model_validate(row.diff_from_previous)
            except ValidationError as exc:
                raise SubjectUnavailableError(
                    str(approval.id), "the stored revision diff is not valid"
                ) from exc

        calculation = PricingStore(self._db, tenant_id=self._tenant_id).get_calculation(
            revision.price_calculation_id
        )
        if calculation is None:
            raise SubjectUnavailableError(
                str(approval.id), "the revision's price calculation is missing"
            )
        try:
            pricing = PriceResult.model_validate(calculation.outputs)
        except ValidationError as exc:
            raise SubjectUnavailableError(
                str(approval.id), "the stored price calculation is not valid"
            ) from exc

        total = requested_total(approval.proposed)
        channel = approval.proposed.get("channel")
        purpose = approval.proposed.get("purpose")

        return (
            QuoteSubject(
                quote_id=view.quote.id,
                state=view.quote.state,
                expires_at=view.quote.expires_at,
                requested_revision=number,
                revision=revision,
                requested_total=total,
                requested_total_matches=(total == revision.total) if total is not None else None,
                pricing=pricing,
                diff=diff,
                itinerary=self._itinerary(revision.itinerary_id, approval.id),
                channel=channel if isinstance(channel, str) else None,
                purpose=purpose if isinstance(purpose, str) else None,
            ),
            self._inquiry(view.quote.inquiry_id),
        )

    def _itinerary(self, itinerary_id: UUID, approval_id: UUID) -> ItinerarySubject:
        record = (
            self._db.execute(
                select(ItineraryRecord).where(
                    ItineraryRecord.tenant_id == self._tenant_id,
                    ItineraryRecord.id == itinerary_id,
                )
            )
            .scalars()
            .first()
        )
        if record is None:
            raise SubjectUnavailableError(str(approval_id), "the itinerary is missing")

        rows = list(
            self._db.execute(
                select(ItineraryItemRecord)
                .where(
                    ItineraryItemRecord.tenant_id == self._tenant_id,
                    ItineraryItemRecord.itinerary_id == itinerary_id,
                )
                .order_by(ItineraryItemRecord.position)
            ).scalars()
        )
        return ItinerarySubject(
            itinerary_id=record.id,
            trip_kind=record.trip_kind,
            option_tier=record.option_tier,
            start_date=record.start_date,
            end_date=record.end_date,
            currency=record.currency,
            total_cost=Money(record.total_cost_paise, record.currency),
            party=record.party,
            occupancy=record.occupancy,
            items=tuple(
                ItineraryItemSubject(
                    component_type=item.component_type,
                    supplier=item.supplier,
                    quantity=item.quantity,
                    unit_basis=item.unit_basis,
                    start_date=item.start_date,
                    end_date=item.end_date,
                    cost=Money(item.cost_paise, item.currency),
                    fare_rules=fare_rules_from(item.offer),
                )
                for item in rows
            ),
        )

    def _inquiry(self, inquiry_id: UUID | None) -> Inquiry | None:
        if inquiry_id is None:
            return None
        inquiry = self._db.get(Inquiry, inquiry_id)
        if inquiry is None or inquiry.tenant_id != self._tenant_id:
            return None
        return inquiry

    def _requirement(self, inquiry_id: UUID) -> RequirementSubject | None:
        row = (
            self._db.execute(
                select(RequirementRow)
                .where(
                    RequirementRow.tenant_id == self._tenant_id,
                    RequirementRow.inquiry_id == inquiry_id,
                )
                .order_by(RequirementRow.version.desc())
                .limit(1)
            )
            .scalars()
            .first()
        )
        return RequirementSubject.from_row(row) if row is not None else None

    def _messages(self, conversation_id: UUID) -> tuple[MessageSubject, ...]:
        rows = list(
            self._db.execute(
                select(Message)
                .where(
                    Message.tenant_id == self._tenant_id,
                    Message.conversation_id == conversation_id,
                    Message.direction == "inbound",
                )
                .order_by(Message.occurred_at.desc())
                .limit(MESSAGE_LIMIT)
            ).scalars()
        )
        return tuple(
            MessageSubject(
                id=message.id,
                channel=message.channel,
                body=message.body,
                occurred_at=message.occurred_at,
            )
            for message in reversed(rows)
        )


__all__ = [
    "MESSAGE_LIMIT",
    "ApprovalSubject",
    "ItineraryItemSubject",
    "ItinerarySubject",
    "MessageSubject",
    "QuoteSubject",
    "RequirementSubject",
    "Span",
    "SubjectService",
    "fare_rules_from",
    "requested_revision",
    "requested_total",
]
