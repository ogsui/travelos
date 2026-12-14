"""Integration tests for consent-filtered campaigns (task 026a). No sends."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from quote_fixtures import make_user
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from travelos.approval.service import ApprovalService
from travelos.outreach.models import CampaignAudience, CampaignTemplate
from travelos.outreach.service import OutreachConfigError, OutreachError, OutreachService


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


def _approved_campaign(db: Session) -> tuple[OutreachService, object, object]:
    requester = make_user(db)
    approver = make_user(db)
    approver.role = "owner"
    db.flush()
    target = OutreachService(db)
    campaign = target.create_campaign(name="Approved", channel="email", created_by=requester.id)
    contact_id = uuid4()
    target.build_audience(
        campaign.id,
        ((contact_id, requester.id),),
        purpose="marketing",
        consent_check=lambda *_args: True,
    )
    submitted = target.submit_campaign(campaign.id, requested_by=requester.id)
    ApprovalService().decide(
        db,
        request_id=submitted.approval_id,
        reviewer_id=approver.id,
        reviewer_role="owner",
        decision="approve",
    )
    db.flush()
    approved = target.approve_campaign(campaign.id, approver=approver.id)
    return target, approved, contact_id


def test_global_stop_overrides_an_approved_campaign(db: Session) -> None:
    target, campaign, contact_id = _approved_campaign(db)
    actor = make_user(db)
    now = datetime(2026, 12, 15, 10, 0, tzinfo=UTC)

    assert target.send_allowed(campaign.id, contact_id, now=now, sent_today=0, cap=2).allowed
    target.set_global_stop(actor_id=actor.id, reason_code="quality_incident")
    result = target.send_allowed(campaign.id, contact_id, now=now, sent_today=0, cap=2)
    assert not result.allowed
    assert "global_stop" in result.reasons
    target.set_global_stop(actor_id=actor.id, reason_code="resolved", stopped=False)
    assert target.send_allowed(campaign.id, contact_id, now=now, sent_today=0, cap=2).allowed


def test_caps_windows_and_auto_pause(db: Session) -> None:
    target, campaign, contact_id = _approved_campaign(db)
    night = datetime(2026, 12, 15, 22, 0, tzinfo=UTC)
    assert (
        "frequency_cap_reached"
        in target.send_allowed(campaign.id, contact_id, now=night, sent_today=2, cap=2).reasons
    )
    assert (
        "outside_send_window"
        in target.send_allowed(campaign.id, contact_id, now=night, sent_today=0, cap=2).reasons
    )

    with pytest.raises(OutreachConfigError):
        target.auto_pause(
            campaign.id,
            complaint_count=1,
            bounce_count=0,
            sent_count=100,
            complaint_threshold_bps=-1,
            bounce_threshold_bps=100,
        )

    paused = target.auto_pause(
        campaign.id,
        complaint_count=10,
        bounce_count=0,
        sent_count=100,
        complaint_threshold_bps=500,
        bounce_threshold_bps=1_000,
    )
    assert paused.status == "paused"
    assert not target.send_allowed(
        campaign.id, contact_id, now=datetime(2026, 12, 15, 10, 0, tzinfo=UTC), sent_today=0, cap=2
    ).allowed


def test_cold_outreach_is_locked_off_in_code_and_database(db: Session) -> None:
    target = OutreachService(db)
    with pytest.raises(OutreachError):
        target.enable_cold_outreach()
    controls = target.controls()
    assert controls.cold_outreach_enabled is False
    with pytest.raises(IntegrityError):
        db.execute(
            text("UPDATE outreach_controls SET cold_outreach_enabled = true WHERE id = :id"),
            {"id": controls.id},
        )
        db.flush()
