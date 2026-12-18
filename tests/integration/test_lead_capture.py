"""Synthetic webhook fixtures: intake, consent claims, attribution and matches."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from sqlalchemy import select, text

from travelos.core.models import HumanTask
from travelos.crm.fingerprints import ContactFingerprinter, normalize_contact_value
from travelos.crm.models import Contact, Customer
from travelos.inquiry.models import Inquiry, LeadAttribution
from travelos.leads.models import LeadConsentClaim, LeadIdentityMatch
from travelos.leads.normalize import normalize
from travelos.leads.service import LeadCaptureService

pytestmark = pytest.mark.integration

FIXTURES = (
    Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "leads" / "webhook_events.jsonl"
)


def fixture_rows() -> list[dict[str, object]]:
    return [json.loads(line) for line in FIXTURES.read_text(encoding="utf-8").splitlines() if line]


def test_webhook_fixtures_create_inquiries_attribution_and_encrypted_bodies(
    db_factory,
) -> None:
    with db_factory() as db:
        service = LeadCaptureService(db)
        for row in fixture_rows():
            service.ingest(normalize(row))
        db.flush()

        inquiries = db.execute(select(Inquiry)).scalars().all()
        assert len(inquiries) == 5
        rows = db.execute(select(LeadAttribution)).scalars().all()
        assert len(rows) == 5
        assert any(row.referrer == "https://ads.example.test" for row in rows)
        assert all("alice@example.test" not in str(row.referrer or "") for row in rows)

        bodies = db.execute(text("SELECT body FROM messages")).scalars().all()
        assert len(bodies) == 5
        assert all(str(body).startswith("enc:v1:") for body in bodies)
        assert all("family holiday" not in str(body) for body in bodies)


def test_replayed_external_id_does_not_create_a_second_lead(db_factory) -> None:
    event = normalize(fixture_rows()[0])
    with db_factory() as db:
        service = LeadCaptureService(db)
        first = service.ingest(event)
        replay = service.ingest(event)
        assert first.message.conversation.id == replay.message.conversation.id
        assert replay.duplicate is True
        assert len(db.execute(select(Inquiry.id)).scalars().all()) == 1


def test_consent_claim_is_per_channel_and_stores_hashes_only(db_factory) -> None:
    with db_factory() as db:
        service = LeadCaptureService(db)
        for row in fixture_rows():
            service.ingest(normalize(row))
        db.flush()

        claims = db.execute(select(LeadConsentClaim)).scalars().all()
        assert len(claims) == 1
        assert claims[0].channel == "lead_ads"
        assert claims[0].purpose == "marketing"
        assert claims[0].status == "claimed"
        audit = db.execute(
            text("SELECT after FROM audit_log WHERE action = 'lead.consent_claimed'")
        ).scalar_one()
        assert "taylor@example.test" not in str(audit)
        assert "9000000001" not in str(audit)


def test_identity_matches_are_suggested_never_merged(db_factory, make_user) -> None:
    user = make_user()
    with db_factory() as db:
        customer = Customer(customer_type="individual", display_name="Synthetic Example")
        db.add(customer)
        db.flush()
        phone = normalize_contact_value("phone", "+91 90000 00001")
        db.add(
            Contact(
                customer_id=customer.id,
                channel="phone",
                value="+91 90000 00001",
                value_hash=ContactFingerprinter().fingerprint("phone", phone),
                verified=True,
                is_primary=True,
            )
        )
        db.flush()
        before = len(db.execute(select(Customer.id)).scalars().all())

        service = LeadCaptureService(db)
        service.ingest(normalize(fixture_rows()[3]))
        db.flush()

        matches = db.execute(select(LeadIdentityMatch)).scalars().all()
        assert len(matches) == 1
        assert matches[0].customer_id == customer.id
        assert matches[0].status == "suggested"
        assert "same_phone_fingerprint" in matches[0].reasons
        assert len(db.execute(select(Customer.id)).scalars().all()) == before
        assert db.execute(select(HumanTask.id)).scalars().all() != []

        confirmed = service.confirm_match(matches[0].id, reviewer_id=user.id)
        assert confirmed.status == "confirmed"
        assert confirmed.confirmed_by == user.id
        assert len(db.execute(select(Customer.id)).scalars().all()) == before
