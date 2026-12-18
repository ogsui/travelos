"""Reproducible offline conversions and A/B tests from real booking records."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from sqlalchemy import select, text

from travelos.ads.adapters import MockAdsAdapter
from travelos.ads.attribution import assign_variant, attribution_key
from travelos.ads.models import AdCampaign, AdConversion
from travelos.ads.service import AdsService, AdsStateError, CreativeIn
from travelos.approval.models import ApprovalRequest
from travelos.booking.models import Booking
from travelos.core.db import DEFAULT_TENANT_ID
from travelos.inquiry.attribution import LeadAttribution
from travelos.inquiry.attribution_service import LeadAttributionService
from travelos.inquiry.models import Inquiry
from travelos.quotes.records import QuoteRecord

pytestmark = pytest.mark.integration

NOW = datetime.now(UTC)


def make_active_campaign(service: AdsService, db, user_id: UUID) -> AdCampaign:
    campaign = service.create_campaign(
        platform="google",
        name="synthetic conversion campaign",
        objective="conversions",
        daily_cap_paise=1_000_000,
        monthly_cap_paise=10_000_000,
        currency="INR",
        creatives=[CreativeIn(kind="text", copy="Synthetic conversion copy.")],
        created_by=user_id,
        absolute_daily_cap_paise=2_000_000,
    )
    approval = db.get(ApprovalRequest, campaign.approval_id)
    assert approval is not None
    approval.status = "approved"
    approval.final = dict(approval.proposed)
    approval.approvals_count = approval.approvals_needed
    approval.reviewer_id = user_id
    approval.decided_at = NOW
    db.flush()
    service.activate_campaign(campaign.id, actor_id=user_id)
    return campaign


def make_booking(db, *, state: str = "CONFIRMED") -> Booking:
    inquiry = Inquiry(
        tenant_id=DEFAULT_TENANT_ID, state="RECEIVED", trip_type="unknown", urgency="normal"
    )
    db.add(inquiry)
    db.flush()
    LeadAttributionService().record(
        db,
        inquiry_id=inquiry.id,
        attribution=LeadAttribution(
            utm_source="google",
            utm_medium="cpc",
            utm_campaign="summer",
            referrer="https://partner.example.test",
            referral_code="FRIEND-20",
        ),
    )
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
        total_paise=500_000,
        currency="INR",
        state=state,
    )
    db.add(booking)
    db.flush()
    return booking


def test_conversion_attribution_is_reproducible_and_idempotent(db_factory, make_user) -> None:
    user = make_user()
    with db_factory() as db:
        service = AdsService(db, adapter=MockAdsAdapter())
        campaign = make_active_campaign(service, db, user.id)
        booking = make_booking(db)

        conversion = service.record_conversion(booking.id, campaign.id, created_by=user.id, now=NOW)
        expected = attribution_key(
            campaign_id=campaign.id,
            booking_id=booking.id,
            utm_source="google",
            utm_medium="cpc",
            utm_campaign="summer",
            referrer="https://partner.example.test",
            referral_code="FRIEND-20",
        )
        assert conversion.attribution_key == expected
        assert conversion.value_paise == 500_000
        assert conversion.status == "pending"

        again = service.record_conversion(booking.id, campaign.id, created_by=user.id, now=NOW)
        assert again.id == conversion.id
        assert len(db.execute(select(AdConversion.id)).scalars().all()) == 1

        pending = make_booking(db, state="HELD")
        with pytest.raises(AdsStateError, match="confirmed"):
            service.record_conversion(pending.id, campaign.id, created_by=user.id, now=NOW)


def test_conversion_upload_uses_the_mock_and_is_idempotent(db_factory, make_user) -> None:
    user = make_user()
    adapter = MockAdsAdapter()
    with db_factory() as db:
        service = AdsService(db, adapter=adapter)
        campaign = make_active_campaign(service, db, user.id)
        booking = make_booking(db)
        service.record_conversion(booking.id, campaign.id, created_by=user.id, now=NOW)

        assert service.upload_conversions(now=NOW) == 1
        assert service.upload_conversions(now=NOW) == 0
        uploaded = db.execute(select(AdConversion)).scalar_one()
        assert uploaded.status == "uploaded"
        assert uploaded.external_ref is not None
        assert [item.action for item in adapter.actions] == ["campaign_create", "conversion_upload"]
        audit = (
            db.execute(
                text("SELECT action FROM audit_log WHERE action = 'ads.conversion_uploaded'")
            )
            .scalars()
            .all()
        )
        assert audit == ["ads.conversion_uploaded"]


def test_ads_read_routes_require_auth(auth_client, login, make_user, db_factory) -> None:
    user = make_user()
    assert auth_client.get("/ads/campaigns").status_code == 401

    with db_factory() as db:
        service = AdsService(db, adapter=MockAdsAdapter())
        campaign = make_active_campaign(service, db, user.id)
        booking = make_booking(db)
        service.record_conversion(booking.id, campaign.id, created_by=user.id, now=NOW)
        db.commit()

    headers = {"Authorization": f"Bearer {login(auth_client, user).json()['access_token']}"}
    campaigns = auth_client.get("/ads/campaigns", headers=headers)
    conversions = auth_client.get("/ads/conversions", headers=headers)
    assert campaigns.status_code == 200
    assert conversions.status_code == 200
    assert [row["status"] for row in campaigns.json()] == ["active"]
    assert [row["status"] for row in conversions.json()] == ["pending"]


def test_ab_test_needs_approval_and_assigns_deterministically(db_factory, make_user) -> None:
    user = make_user()
    with db_factory() as db:
        service = AdsService(db, adapter=MockAdsAdapter())
        campaign = make_active_campaign(service, db, user.id)
        test = service.create_ab_test(
            campaign.id,
            name="synthetic subject-line test",
            variants=("control", "variant-a"),
            created_by=user.id,
        )
        assert test.status == "pending_approval"
        with pytest.raises(AdsStateError, match="approval"):
            service.start_ab_test(test.id, actor_id=user.id)

        approval = db.get(ApprovalRequest, test.approval_id)
        assert approval is not None
        approval.status = "approved"
        approval.final = dict(approval.proposed)
        approval.approvals_count = approval.approvals_needed
        approval.reviewer_id = user.id
        approval.decided_at = NOW
        db.flush()
        service.start_ab_test(test.id, actor_id=user.id)
        subject = UUID("99999999-9999-7999-8999-999999999999")
        assert service.assign_variant(test.id, subject) == assign_variant(
            test.id, subject, ("control", "variant-a")
        )
