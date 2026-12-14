"""Integration tests for grounded support and human-only requests (task 023a).

No message is sent and no booking/cancellation/refund is executed.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from quote_fixtures import make_quote_for, make_user
from sqlalchemy import select
from sqlalchemy.orm import Session

from travelos.booking.models import Booking
from travelos.core.db import DEFAULT_TENANT_ID
from travelos.core.models import AuditLog, HumanTask
from travelos.support.models import SupportRequest
from travelos.support.service import (
    FALLBACK,
    SupportConfigError,
    SupportService,
    compute_charge,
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
