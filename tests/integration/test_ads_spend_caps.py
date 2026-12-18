"""Ads spend caps, approval gates, owner-only budgets and anomaly pause."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

import pytest
from sqlalchemy import select, text

from travelos.ads.adapters import MockAdsAdapter
from travelos.ads.models import AdBudgetChange, AdCampaign, AdCreative, AdSpend
from travelos.ads.service import (
    AdSpendCapExceeded,
    AdsService,
    AdsStateError,
    CreativeIn,
)
from travelos.approval.models import ApprovalRequest
from travelos.core.models import HumanTask

pytestmark = pytest.mark.integration

ABSOLUTE_CAP = 1_000_000


def make_service(db, adapter: MockAdsAdapter | None = None) -> AdsService:
    return AdsService(db, adapter=adapter or MockAdsAdapter())


def make_campaign(service: AdsService, db, user_id: UUID, *, daily: int = 100_000) -> AdCampaign:
    campaign = service.create_campaign(
        platform="google",
        name="synthetic family holiday campaign",
        objective="leads",
        daily_cap_paise=daily,
        monthly_cap_paise=2_000_000,
        currency="INR",
        creatives=[CreativeIn(kind="text", copy="Synthetic family holiday offer copy.")],
        created_by=user_id,
        absolute_daily_cap_paise=ABSOLUTE_CAP,
    )
    db.flush()
    return campaign


def approve(db, campaign: AdCampaign, user_id: UUID) -> None:
    approval = db.get(ApprovalRequest, campaign.approval_id)
    assert approval is not None
    approval.status = "approved"
    approval.final = dict(approval.proposed)
    approval.reviewer_id = user_id
    approval.approvals_count = approval.approvals_needed
    approval.decided_at = datetime.now(UTC)
    db.flush()


def test_campaign_needs_a1_approval_before_activation(db_factory, make_user) -> None:
    user = make_user()
    adapter = MockAdsAdapter()
    with db_factory() as db:
        service = make_service(db, adapter)
        campaign = make_campaign(service, db, user.id)
        assert campaign.status == "pending_approval"
        assert db.execute(select(AdCreative.id)).scalars().all() != []
        with pytest.raises(AdsStateError, match="approval"):
            service.activate_campaign(campaign.id, actor_id=user.id)
        approve(db, campaign, user.id)
        active = service.activate_campaign(campaign.id, actor_id=user.id)
        assert active.status == "active"
        assert active.external_ref is not None
        assert len(adapter.actions) == 1


def test_spend_caps_are_enforced_in_code_and_replay_is_idempotent(db_factory, make_user) -> None:
    user = make_user()
    now = datetime.now(UTC)
    with db_factory() as db:
        service = make_service(db)
        campaign = make_campaign(service, db, user.id)
        approve(db, campaign, user.id)
        service.activate_campaign(campaign.id, actor_id=user.id)

        service.record_spend(
            campaign.id,
            amount_paise=60_000,
            currency="INR",
            external_ref="spend-1",
            occurred_at=now,
        )
        service.record_spend(
            campaign.id,
            amount_paise=60_000,
            currency="INR",
            external_ref="spend-1",
            occurred_at=now,
        )
        assert len(db.execute(select(AdSpend.id)).scalars().all()) == 1

        with pytest.raises(AdSpendCapExceeded, match="daily_cap"):
            service.record_spend(
                campaign.id,
                amount_paise=50_000,
                currency="INR",
                external_ref="spend-2",
                occurred_at=now,
            )
        with pytest.raises(ValueError, match="currency"):
            service.record_spend(
                campaign.id,
                amount_paise=1_000,
                currency="USD",
                external_ref="spend-3",
                occurred_at=now,
            )
        assert len(db.execute(select(AdSpend.id)).scalars().all()) == 1


def test_budget_increase_is_owner_only_and_hard_capped(db_factory, make_user) -> None:
    user = make_user()
    with db_factory() as db:
        service = make_service(db)
        campaign = make_campaign(service, db, user.id)
        change = service.request_budget_increase(campaign.id, 200_000, user.id)
        assert change.status == "pending"
        assert db.execute(select(HumanTask.id)).scalars().all() != []

        with pytest.raises(AdsStateError, match="owner"):
            service.apply_budget_increase(
                change.id,
                owner_id=user.id,
                owner_role="agent",
                max_daily_cap_paise=ABSOLUTE_CAP,
            )
        service.apply_budget_increase(
            change.id,
            owner_id=user.id,
            owner_role="owner",
            max_daily_cap_paise=ABSOLUTE_CAP,
        )
        assert db.get(AdCampaign, campaign.id).daily_cap_paise == 200_000

        too_big = service.request_budget_increase(campaign.id, ABSOLUTE_CAP + 1, user.id)
        with pytest.raises(AdSpendCapExceeded, match="cap"):
            service.apply_budget_increase(
                too_big.id,
                owner_id=user.id,
                owner_role="owner",
                max_daily_cap_paise=ABSOLUTE_CAP,
            )
        assert db.get(AdBudgetChange, too_big.id).status == "pending"


def test_anomaly_only_pauses_and_records_reason_codes(db_factory, make_user) -> None:
    user = make_user()
    adapter = MockAdsAdapter()
    with db_factory() as db:
        service = make_service(db, adapter)
        campaign = make_campaign(service, db, user.id)
        approve(db, campaign, user.id)
        service.activate_campaign(campaign.id, actor_id=user.id)

        reasons = service.detect_anomaly(
            campaign.id,
            now=datetime.now(UTC),
            daily_spend_paise=50_000,
            impressions=10_000,
            clicks=1,
            max_daily_spend_paise=40_000,
            min_clicks_per_mille=5,
        )
        assert "spend_spike" in reasons
        assert "ctr_drop" in reasons
        assert db.get(AdCampaign, campaign.id).status == "paused"
        assert [item.action for item in adapter.actions] == ["campaign_create", "pause"]
        audit = db.execute(
            text("SELECT after FROM audit_log WHERE action = 'ads.auto_pause'")
        ).scalar_one()
        assert "spend_spike" in str(audit)
