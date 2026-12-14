"""Integration tests for consent-filtered campaigns (task 026a). No sends."""

from __future__ import annotations

from uuid import uuid4

import pytest
from quote_fixtures import make_user
from sqlalchemy import select
from sqlalchemy.orm import Session

from travelos.approval.service import ApprovalService
from travelos.outreach.models import CampaignAudience, CampaignTemplate
from travelos.outreach.service import OutreachError, OutreachService


def test_campaign_audience_and_envelope_are_approval_gated(db: Session) -> None:
    requester = make_user(db)
    approver = make_user(db)
    approver.role = "owner"
    db.flush()
    target = OutreachService(db)

    campaign = target.create_campaign(
        name="Synthetic campaign", channel="email", created_by=requester.id
    )
    template = target.add_template(
        campaign_id=campaign.id,
        variant="A",
        template_key="synthetic-template",
        body="Synthetic approved template body",
        approved_by=requester.id,
    )
    assert list(db.execute(select(CampaignTemplate)).scalars()) == [template]

    consented, blocked = uuid4(), uuid4()
    targeted, excluded = target.build_audience(
        campaign.id,
        ((consented, requester.id), (blocked, approver.id)),
        purpose="marketing",
        consent_check=lambda contact_id, _channel, _purpose: contact_id == consented,
    )
    assert (targeted, excluded) == (1, 1)
    rows = list(
        db.execute(
            select(CampaignAudience).where(CampaignAudience.campaign_id == campaign.id)
        ).scalars()
    )
    assert {row.status for row in rows} == {"targeted", "excluded"}
    assert next(row for row in rows if row.status == "excluded").reason_code == "no_valid_consent"
    assert not target.in_envelope(campaign.id, blocked)

    submitted = target.submit_campaign(campaign.id, requested_by=requester.id)
    assert submitted.status == "pending_approval"
    assert submitted.approval_id is not None
    ApprovalService().decide(
        db,
        request_id=submitted.approval_id,
        reviewer_id=approver.id,
        reviewer_role="owner",
        decision="approve",
    )
    db.flush()
    approved = target.approve_campaign(campaign.id, approver=approver.id)
    assert approved.status == "approved"
    assert target.in_envelope(campaign.id, consented)
    assert not target.in_envelope(campaign.id, blocked)


def test_empty_audience_cannot_be_submitted(db: Session) -> None:
    requester = make_user(db)
    target = OutreachService(db)
    campaign = target.create_campaign(name="Empty", channel="sms", created_by=requester.id)
    with pytest.raises(OutreachError):
        target.submit_campaign(campaign.id, requested_by=requester.id)
