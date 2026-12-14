"""Integration tests for segments, consent filters and reactivation (task 025)."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from quote_fixtures import make_quote_for
from sqlalchemy.orm import Session

from travelos.booking.models import Booking
from travelos.core.audit import Actor
from travelos.core.db import DEFAULT_TENANT_ID
from travelos.crm.consent import ConsentService
from travelos.crm.models import Contact, Customer
from travelos.crm.segments import SegmentService
from travelos.crm.service import CRMService
from travelos.inquiry.models import Inquiry

NOW = datetime(2026, 12, 15, 9, 0, tzinfo=UTC)


def make_customer(db: Session, *, consented: bool) -> tuple[Customer, Contact]:
    crm = CRMService()
    customer = crm.create_customer(
        db,
        customer_type="individual",
        display_name="Synthetic Customer",
        segment=None,
        actor=Actor.system(),
    )
    contact = crm.create_contact(
        db,
        customer_id=customer.id,
        channel="email",
        value=f"customer-{uuid4().hex[:8]}@example.test",
        verified=True,
        is_primary=True,
        language="en",
        actor=Actor.system(),
    )
    contact.value_hash = hashlib.sha256(contact.value.encode()).hexdigest()
    if consented:
        ConsentService().grant(
            db,
            contact_id=contact.id,
            channel="email",
            purpose="marketing",
            source="synthetic-test",
            proof_ref=None,
            actor=Actor.system(),
            now=NOW,
        )
    db.flush()
    return customer, contact


def test_insights_are_explainable_and_consent_filters_audiences(db: Session) -> None:
    consented, consented_contact = make_customer(db, consented=True)
    unconsented, _ = make_customer(db, consented=False)

    inquiry = Inquiry(
        tenant_id=DEFAULT_TENANT_ID,
        customer_id=consented.id,
        trip_type="package",
    )
    db.add(inquiry)
    db.flush()
    quote = make_quote_for(db, inquiry.id)
    db.add(
        Booking(
            tenant_id=DEFAULT_TENANT_ID,
            quote_id=quote.id,
            revision_number=1,
            supplier="MockAir",
            offer_id="offer-crm",
            traveller_count=2,
            total_paise=100_000,
            currency="INR",
            state="CONFIRMED",
            created_at=NOW - timedelta(days=400),
        )
    )
    db.flush()

    service = SegmentService(db)
    insights = service.insights(now=NOW)
    by_customer = {item.customer_id: item for item in insights}
    assert len(insights) == 2
    assert by_customer[consented.id].last_booking == (NOW - timedelta(days=400)).date()
    assert len(by_customer[consented.id].to_dict()["reasons"]) == 3
    assert by_customer[unconsented.id].last_booking is None

    audience = service.audience(insights, channel="email", purpose="marketing")
    assert [entry.contact_id for entry in audience] == [consented_contact.id]

    reactivation = service.reactivation(
        insights, now=NOW.date(), channel="email", purpose="marketing"
    )
    assert [entry.customer_id for entry in reactivation] == [consented.id]


def test_audience_can_be_filtered_by_label(db: Session) -> None:
    customer, _ = make_customer(db, consented=True)
    insight = SegmentService(db).insights(now=NOW)[0]
    assert insight.customer_id == customer.id
    assert (
        SegmentService(db).audience(
            (insight,), channel="email", purpose="marketing", label="does-not-exist"
        )
        == ()
    )
