"""Integration tests for consent-gated post-sales records (task 024a).

No message is sent and no reward is paid.
"""

from __future__ import annotations

from uuid import uuid4

import pytest
from quote_fixtures import make_quote_for, make_user
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from travelos.approval.service import ApprovalService
from travelos.booking.models import Booking
from travelos.core.db import DEFAULT_TENANT_ID
from travelos.postsales.models import FeedbackRequest, ReferralCode, RewardLedger
from travelos.postsales.models import Testimonial as _Testimonial
from travelos.postsales.service import PostSalesConfigError, PostSalesError, PostSalesService


def seed_booking(db: Session) -> Booking:
    quote = make_quote_for(db, None)
    row = Booking(
        tenant_id=DEFAULT_TENANT_ID,
        quote_id=quote.id,
        revision_number=1,
        supplier="MockAir",
        offer_id="offer-postsales",
        traveller_count=2,
        total_paise=108_400,
        currency="INR",
        state="CONFIRMED",
    )
    db.add(row)
    db.flush()
    return row


def test_testimonial_requires_consent(db: Session) -> None:
    target = PostSalesService(db)
    with pytest.raises(PostSalesError):
        target.add_testimonial(
            customer_id=uuid4(),
            body="Synthetic praise",
            consent_ref="   ",
            created_by=uuid4(),
        )

    with pytest.raises(IntegrityError):
        db.execute(
            text(
                "INSERT INTO testimonials "
                "(id, tenant_id, created_at, updated_at, customer_id, body, consent_ref, status) "
                "VALUES (:id, :tenant, now(), now(), :customer, 'text', '', 'draft')"
            ),
            {"id": uuid4(), "tenant": DEFAULT_TENANT_ID, "customer": uuid4()},
        )
        db.flush()


def test_testimonial_publishing_is_locked_behind_approval(db: Session) -> None:
    requester = make_user(db)
    publisher = make_user(db)
    target = PostSalesService(db)

    testimonial = target.add_testimonial(
        customer_id=requester.id,
        body="Synthetic real customer text",
        consent_ref="consent-synthetic-1",
        created_by=requester.id,
    )
    assert testimonial.status == "draft"
    with pytest.raises(PostSalesError):
        target.publish_testimonial(testimonial.id, publisher=publisher.id)

    submitted = target.submit_testimonial(testimonial.id, requested_by=requester.id)
    assert submitted.status == "pending_approval"
    with pytest.raises(PostSalesError):
        target.publish_testimonial(testimonial.id, publisher=publisher.id)

    owner = make_user(db)
    owner.role = "owner"
    db.flush()
    ApprovalService().decide(
        db,
        request_id=submitted.approval_id,
        reviewer_id=owner.id,
        reviewer_role="owner",
        decision="approve",
    )
    db.flush()
    published = target.publish_testimonial(testimonial.id, publisher=owner.id)
    assert published.status == "published"
    assert list(db.execute(select(_Testimonial)).scalars()) == [published]


def test_feedback_referral_and_reward_need_approval(db: Session) -> None:
    booking = seed_booking(db)
    requester = make_user(db)
    target = PostSalesService(db)

    feedback = target.request_feedback(
        booking_id=booking.id, channel="email", requested_by=requester.id
    )
    assert feedback.status == "pending"

    code = target.create_referral_code(
        customer_id=requester.id, code="SYN-REF-1", created_by=requester.id
    )
    assert code.status == "active"

    with pytest.raises(PostSalesConfigError):
        target.request_reward(
            referral_code_id=code.id,
            amount_paise=None,
            currency="INR",
            reason_code="referral",
            requested_by=requester.id,
        )

    reward = target.request_reward(
        referral_code_id=code.id,
        amount_paise=50_000,
        currency="INR",
        reason_code="referral",
        requested_by=requester.id,
    )
    assert reward.status == "requested"
    assert reward.amount_paise == 50_000
    assert list(db.execute(select(RewardLedger)).scalars()) == [reward]
    assert list(db.execute(select(ReferralCode)).scalars()) == [code]
    assert list(db.execute(select(FeedbackRequest)).scalars()) == [feedback]
