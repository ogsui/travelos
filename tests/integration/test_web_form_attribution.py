"""Public form submissions create inquiries with source attribution."""

from __future__ import annotations

from uuid import UUID, uuid4

import pytest
from sqlalchemy import select, text

from travelos.inquiry.models import Inquiry, LeadAttribution

pytestmark = pytest.mark.integration

ATTRIBUTION = {
    "utm_source": "google",
    "utm_medium": "cpc",
    "utm_campaign": "summer",
    "utm_term": "family holiday",
    "utm_content": "banner-a",
    "referrer": "https://partner.example.test/landing?email=alice@example.test",
    "referral_code": "FRIEND-20",
}


def form_payload(*, submission_id: UUID | None = None, **updates: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "submission_id": str(submission_id or uuid4()),
        "name": "Taylor Example",
        "email": "taylor@example.test",
        "phone": None,
        "message": "Please help plan a synthetic trip.",
        "website": "",
    }
    payload.update(updates)
    return payload


def test_form_submission_creates_one_inquiry_with_attribution(auth_client, db_factory) -> None:
    response = auth_client.post("/channels/web-form", json=form_payload(**ATTRIBUTION))
    assert response.status_code == 202, response.text

    with db_factory() as db:
        inquiries = list(db.execute(select(Inquiry)).scalars())
        assert len(inquiries) == 1
        inquiry = inquiries[0]
        assert inquiry.state == "RECEIVED"
        assert inquiry.conversation_id is not None

        rows = list(db.execute(select(LeadAttribution)).scalars())
        assert len(rows) == 1
        row = rows[0]
        assert row.inquiry_id == inquiry.id
        assert row.utm_source == "google"
        assert row.utm_campaign == "summer"
        assert row.referrer == "https://partner.example.test"
        assert row.referral_code == "FRIEND-20"

        audit = db.execute(
            text("SELECT after FROM audit_log WHERE action = 'lead.attribution_recorded'")
        ).scalar_one()
    assert "alice@example.test" not in str(audit)
    assert "/landing" not in str(audit)


def test_form_replay_does_not_create_a_second_inquiry(auth_client, db_factory) -> None:
    payload = form_payload(**ATTRIBUTION)
    first = auth_client.post("/channels/web-form", json=payload)
    replay = auth_client.post("/channels/web-form", json=payload)

    assert first.status_code == 202
    assert replay.status_code == 202
    assert replay.json()["duplicate"] is True
    with db_factory() as db:
        assert len(db.execute(select(Inquiry.id)).scalars().all()) == 1
        assert len(db.execute(select(LeadAttribution.id)).scalars().all()) == 1


def test_every_web_form_lead_has_an_attribution_row(auth_client, db_factory) -> None:
    response = auth_client.post("/channels/web-form", json=form_payload())
    assert response.status_code == 202, response.text

    with db_factory() as db:
        inquiry = db.execute(select(Inquiry)).scalar_one()
        row = db.execute(select(LeadAttribution)).scalar_one()
        assert row.inquiry_id == inquiry.id
        assert row.utm_source is None
        assert row.referrer is None
        assert row.referral_code is None


def test_honeypot_creates_no_inquiry(auth_client, db_factory) -> None:
    response = auth_client.post(
        "/channels/web-form", json=form_payload(website="spam.example.test", **ATTRIBUTION)
    )
    assert response.status_code == 202
    with db_factory() as db:
        assert db.execute(select(Inquiry.id)).scalars().all() == []
        assert db.execute(select(LeadAttribution.id)).scalars().all() == []


@pytest.mark.parametrize(
    "updates",
    [
        {"utm_source": "x" * 201},
        {"referrer": "javascript:alert(1)"},
        {"referral_code": "bad code"},
    ],
)
def test_invalid_attribution_is_rejected(auth_client, updates: dict[str, object]) -> None:
    response = auth_client.post("/channels/web-form", json=form_payload(**updates))
    assert response.status_code == 422
