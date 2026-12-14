"""Integration tests for grounded support and human-only requests (task 023a).

No message is sent and no booking/cancellation/refund is executed.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from quote_fixtures import make_inquiry, make_quote_for, make_user
from sqlalchemy import select
from sqlalchemy.orm import Session

from travelos.booking.models import Booking
from travelos.core.db import DEFAULT_TENANT_ID
from travelos.core.models import AuditLog, HumanTask
from travelos.inquiry.models import MessageDraft
from travelos.support.models import SupportIncident, SupportRequest
from travelos.support.service import (
    FALLBACK,
    SupportConfigError,
    SupportService,
    compute_charge,
    detect_complaint,
)


def seed_booking(db: Session) -> Booking:
    quote = make_quote_for(db, None)
    row = Booking(
        tenant_id=DEFAULT_TENANT_ID,
        quote_id=quote.id,
        revision_number=1,
        supplier="MockAir",
        offer_id="offer-support",
        traveller_count=2,
        total_paise=108_400,
        currency="INR",
        state="CONFIRMED",
    )
    db.add(row)
    db.flush()
    return row


def test_grounded_answer_and_fallback(db: Session) -> None:
    approver = make_user(db)
    target = SupportService(db)
    article = target.add_article(
        intent="status",
        question_key="  Where is my booking?  ",
        body="Synthetic approved status text",
        source_ref="synthetic-kb:status-v1",
        approved_by=approver.id,
        now=datetime.now(UTC),
    )

    grounded = target.answer(intent="status", question="where   is my booking?")
    assert grounded.grounded
    assert grounded.article_id == article.id
    assert grounded.source_ref == "synthetic-kb:status-v1"
    assert grounded.text == "Synthetic approved status text"

    fallback = target.answer(intent="visa", question="What visa do I need?")
    assert fallback.text == FALLBACK
    assert fallback.source_ref is None
    assert fallback.article_id is None
    db.flush()
    assert (
        len(
            list(
                db.execute(
                    select(AuditLog).where(AuditLog.action == "support.kb_article_added")
                ).scalars()
            )
        )
        == 1
    )


def test_request_records_human_task_and_never_executes(db: Session) -> None:
    booking = seed_booking(db)
    requester = make_user(db)
    target = SupportService(db)
    charge = compute_charge(kind="cancel", charge_rules={"cancel": 5_000})

    request = target.create_request(
        booking_id=booking.id,
        kind="cancel",
        reason_code="customer_request",
        requested_by=requester.id,
        charge_paise=charge,
        currency=booking.currency,
    )

    assert request.status == "requested"
    assert request.charge_paise == 5_000
    assert request.currency == "INR"
    assert booking.state == "CONFIRMED"
    assert list(db.execute(select(SupportRequest)).scalars()) == [request]
    tasks = list(
        db.execute(
            select(HumanTask).where(HumanTask.task_type == "support.request_execution")
        ).scalars()
    )
    assert len(tasks) == 1
    assert tasks[0].subject_id == request.id

    with pytest.raises(SupportConfigError):
        compute_charge(kind="refund", charge_rules={})


def test_charge_requires_exact_paise_and_matching_currency(db: Session) -> None:
    booking = seed_booking(db)
    requester = make_user(db)
    target = SupportService(db)

    with pytest.raises(SupportConfigError):
        target.create_request(
            booking_id=booking.id,
            kind="refund",
            reason_code="customer_request",
            requested_by=requester.id,
            charge_paise=100,
            currency="USD",
        )


def test_disruption_pages_staff_urgently_without_sending(db: Session) -> None:
    booking = seed_booking(db)
    detector = make_user(db)
    target = SupportService(db)

    incident = target.record_disruption(
        booking_id=booking.id,
        signal_code="flight_delay_4h",
        source_ref="synthetic-supplier-signal",
        detected_by=detector.id,
    )

    assert incident.severity == "urgent"
    assert incident.status == "open"
    task = db.execute(select(HumanTask).where(HumanTask.subject_id == incident.id)).scalars().one()
    assert task.priority == "urgent"
    assert task.assignee_role == "owner"
    assert list(db.execute(select(SupportIncident)).scalars()) == [incident]


def test_complaint_detection_keeps_only_codes(db: Session) -> None:
    assert detect_complaint("I am not happy, I want a refund") == (
        "dissatisfaction",
        "refund_mention",
    )
    assert detect_complaint("Where is my booking?") == ()

    detector = make_user(db)
    target = SupportService(db)
    incident = target.record_complaint(
        booking_id=None,
        text="This is the worst service, I want compensation",
        source_ref="synthetic-message",
        detected_by=detector.id,
    )
    assert incident is not None
    assert "compensation" in incident.signal_code
    assert "worst service" not in incident.signal_code
    assert "worst service" not in str(incident.source_ref)
    task = db.execute(select(HumanTask).where(HumanTask.subject_id == incident.id)).scalars().one()
    assert task.assignee_role == "owner"


def test_reply_is_a_draft_behind_an_approval(db: Session) -> None:
    booking = seed_booking(db)
    requester = make_user(db)
    inquiry_id = make_inquiry(db)
    db.flush()
    target = SupportService(db)

    draft = target.request_reply(
        booking_id=booking.id,
        inquiry_id=inquiry_id,
        channel="email",
        body="Synthetic approved reply text",
        requested_by=requester.id,
    )

    assert draft.status == "draft"
    assert draft.kind == "sales_reply"
    assert draft.body == "Synthetic approved reply text"
    assert list(db.execute(select(MessageDraft)).scalars()) == [draft]
    assert booking.state == "CONFIRMED"
