"""Weekly digest delivery gates and never-auto-applied recommendations."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from sqlalchemy import select, text

from travelos.analytics.service import AnalyticsDigestService
from travelos.approval.models import ApprovalRequest
from travelos.billing.models import LedgerEntry
from travelos.booking.models import Booking
from travelos.core.db import DEFAULT_TENANT_ID
from travelos.crm.models import Consent, Contact, Customer
from travelos.inquiry.models import Inquiry
from travelos.quotes.records import QuoteRecord

pytestmark = pytest.mark.integration

NOW = datetime.now(UTC)


def consented_contact(
    db, *, verified: bool = True, channel: str = "email"
) -> tuple[Customer, Contact]:
    customer = Customer(customer_type="individual", display_name="Synthetic Owner")
    db.add(customer)
    db.flush()
    contact = Contact(
        customer_id=customer.id,
        channel=channel,
        value="owner@example.test",
        value_hash="b" * 64,
        verified=verified,
        is_primary=True,
    )
    db.add(contact)
    db.flush()
    db.add(
        Consent(
            contact_id=contact.id,
            channel=channel,
            purpose="reminders",
            status="granted",
            source="synthetic-owner-setup",
            proof_ref="synthetic-proof",
            granted_at=NOW - timedelta(days=1),
        )
    )
    db.flush()
    return customer, contact


def test_digest_delivery_requires_verified_consented_contact(db_factory, make_user) -> None:
    user = make_user()
    with db_factory() as db:
        service = AnalyticsDigestService(db)
        digest = service.build_weekly_digest(now=NOW, created_by=user.id)
        assert digest.metric_count > 0
        assert "analytics.revenue_paise" in digest.body

        with pytest.raises(ValueError, match="verified"):
            service.deliver_digest(
                digest.id,
                contact_id=uuid_unverified(db),
                channel="email",
                purpose="reminders",
            )

        _, contact = consented_contact(db)
        inquiry = Inquiry(
            tenant_id=DEFAULT_TENANT_ID, state="RECEIVED", trip_type="unknown", urgency="normal"
        )
        db.add(inquiry)
        db.flush()
        draft = service.deliver_digest(
            digest.id, contact_id=contact.id, channel="email", purpose="reminders"
        )
        assert draft.channel == "email"
        raw = db.execute(
            text("SELECT body FROM message_drafts WHERE id = :id"), {"id": draft.id}
        ).scalar_one()
        assert str(raw).startswith("enc:v1:")


def test_recommendations_are_approval_proposals_never_auto_applied(db_factory, make_user) -> None:
    user = make_user()
    with db_factory() as db:
        customer = Customer(customer_type="individual", display_name="Synthetic Repeat")
        db.add(customer)
        db.flush()
        inquiry = Inquiry(
            tenant_id=DEFAULT_TENANT_ID,
            customer_id=customer.id,
            state="PRICED",
            trip_type="package",
            urgency="normal",
        )
        db.add(inquiry)
        db.flush()
        quote = QuoteRecord(
            tenant_id=DEFAULT_TENANT_ID,
            inquiry_id=inquiry.id,
            current_revision=1,
            state="DRAFT",
            expires_at=NOW + timedelta(days=1),
        )
        db.add(quote)
        db.flush()
        booking = Booking(
            tenant_id=DEFAULT_TENANT_ID,
            quote_id=quote.id,
            revision_number=1,
            supplier="Synthetic Supplier",
            offer_id="synthetic-offer",
            traveller_count=2,
            total_paise=200_000,
            currency="INR",
        )
        db.add(booking)
        db.flush()
        for kind, amount in (("customer_receipt", 200_000), ("margin", 10_000)):
            db.add(
                LedgerEntry(
                    tenant_id=DEFAULT_TENANT_ID,
                    booking_id=booking.id,
                    kind=kind,
                    amount_paise=amount,
                    currency="INR",
                    source_type="package",
                )
            )
        db.flush()

        service = AnalyticsDigestService(db)
        items = service.create_recommendations(
            now=NOW,
            min_margin_bps=50_000,
            min_repeat_bps=2_000,
            created_by=user.id,
        )
        assert len(items) == 2
        assert all(item.status == "pending_approval" for item in items)
        approvals = (
            db.execute(
                select(ApprovalRequest).where(
                    ApprovalRequest.action_type == "analytics.apply_recommendation"
                )
            )
            .scalars()
            .all()
        )
        assert len(approvals) == 2

        with pytest.raises(ValueError, match="approval"):
            service.apply_recommendation(items[0].id, approver_id=user.id)

        approval = db.get(ApprovalRequest, items[0].approval_id)
        assert approval is not None
        approval.status = "approved"
        approval.final = dict(approval.proposed)
        approval.approvals_count = approval.approvals_needed
        approval.reviewer_id = user.id
        approval.decided_at = NOW
        db.flush()
        applied = service.apply_recommendation(items[0].id, approver_id=user.id)
        assert applied.status == "applied"
        assert applied.applied_by == user.id
        assert applied.applied_at is not None
        audit = (
            db.execute(
                text(
                    "SELECT action FROM audit_log WHERE action = 'analytics.recommendation_applied'"
                )
            )
            .scalars()
            .all()
        )
        assert audit == ["analytics.recommendation_applied"]


def uuid_unverified(db) -> UUID:
    customer, contact = consented_contact(db, verified=False)
    del customer
    return contact.id
