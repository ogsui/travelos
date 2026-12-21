"""Privacy export, erasure, retention, encryption check and worker wiring (task 038)."""

from __future__ import annotations

import json
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import Session, sessionmaker

from travelos.analytics.models import AnalyticsDigest, AnalyticsRecommendation
from travelos.approval.models import ApprovalRequest
from travelos.approval.service import ApprovalService
from travelos.channels.models import Conversation, Message
from travelos.conversation.models import ConversationHandoff
from travelos.core.audit import Actor
from travelos.core.clock import ManualClock
from travelos.core.config import Mode, Settings
from travelos.core.models import AuditLog, HumanTask, User
from travelos.crm.models import Consent, Contact, Customer, Traveller
from travelos.inquiry.models import Inquiry, MessageDraft
from travelos.privacy import cli as privacy_cli
from travelos.privacy.binding import parse_proposal, proposal_for
from travelos.privacy.erasure_service import PrivacyErasureService
from travelos.privacy.errors import (
    PrivacyConfigError,
    PrivacyConflictError,
    PrivacyNotFoundError,
    PrivacyPermissionError,
    PrivacyValidationError,
)
from travelos.privacy.export_service import PrivacyExportService
from travelos.privacy.models import PrivacyErasure
from travelos.privacy.retention import RetentionService
from travelos.privacy.snapshot import load_customer_snapshot
from travelos.security.encryption_check import (
    check_encryption,
    encrypted_columns,
)
from travelos.security.encryption_check import main as encryption_main
from travelos.security.totp import generate_code
from travelos.worker import tasks as worker_tasks

pytestmark = pytest.mark.integration

NOW = datetime(2026, 12, 20, 9, 0, tzinfo=UTC)
PII_MARKERS = (
    "Synthetic Privacy Family",
    "+919000000001",
    "Synthetic message body",
    "Synthetic draft body",
    "Synthetic handoff summary",
    "F7000123",
    "SYNTHETIC TRAVELLER",
)


def add_user(db: Session, role: str = "owner", email: str | None = None) -> User:
    user = User(
        email=email or f"{role}-{uuid4().hex[:8]}@example.test",
        password_hash="synthetic-hash",
        role=role,
    )
    db.add(user)
    db.flush()
    return user


def seed_customer(db: Session, *, owner_id: Any = None, tenant_id: Any = None) -> dict[str, Any]:
    customer = Customer(
        customer_type="family",
        display_name="Synthetic Privacy Family",
        segment="holiday",
        owner_user_id=owner_id,
        lifetime_value_paise=123_456,
        **({"tenant_id": tenant_id} if tenant_id is not None else {}),
    )
    db.add(customer)
    db.flush()
    contact = Contact(
        customer_id=customer.id,
        channel="whatsapp",
        value="+919000000001",
        verified=True,
        is_primary=True,
        language="en",
        **({"tenant_id": tenant_id} if tenant_id is not None else {}),
    )
    db.add(contact)
    db.flush()
    consent = Consent(
        contact_id=contact.id,
        channel="whatsapp",
        purpose="marketing",
        status="granted",
        source="web_form",
        proof_ref="synthetic-proof",
        **({"tenant_id": tenant_id} if tenant_id is not None else {}),
    )
    db.add(consent)
    traveller = Traveller(
        customer_id=customer.id,
        full_name_as_passport="SYNTHETIC TRAVELLER",
        dob=date(1985, 1, 1),
        gender="F",
        passport_no="F7000123",
        passport_expiry=date(2030, 1, 1),
        nationality="IN",
        is_minor=True,
        meal_pref="veg",
        seat_pref="window",
        **({"tenant_id": tenant_id} if tenant_id is not None else {}),
    )
    db.add(traveller)
    conversation = Conversation(
        customer_id=customer.id,
        contact_id=contact.id,
        channel="whatsapp",
        external_thread_id=f"synthetic-thread-{uuid4()}",
        last_inbound_at=NOW,
        **({"tenant_id": tenant_id} if tenant_id is not None else {}),
    )
    db.add(conversation)
    db.flush()
    message = Message(
        conversation_id=conversation.id,
        direction="inbound",
        channel="whatsapp",
        body="Synthetic message body",
        media_refs=["synthetic-media-1"],
        external_id=f"synthetic-msg-{uuid4()}",
        occurred_at=NOW,
        **({"tenant_id": tenant_id} if tenant_id is not None else {}),
    )
    db.add(message)
    inquiry = Inquiry(
        customer_id=customer.id,
        conversation_id=conversation.id,
        lost_reason="Synthetic lost reason",
        **({"tenant_id": tenant_id} if tenant_id is not None else {}),
    )
    db.add(inquiry)
    db.flush()
    draft = MessageDraft(
        inquiry_id=inquiry.id,
        conversation_id=conversation.id,
        contact_id=contact.id,
        channel="whatsapp",
        body="Synthetic draft body",
        question_codes=["trip_type"],
        **({"tenant_id": tenant_id} if tenant_id is not None else {}),
    )
    db.add(draft)
    task = HumanTask(
        task_type="handoff.test",
        title="Synthetic handoff task",
        **({"tenant_id": tenant_id} if tenant_id is not None else {}),
    )
    db.add(task)
    db.flush()
    handoff = ConversationHandoff(
        inquiry_id=inquiry.id,
        conversation_id=conversation.id,
        human_task_id=task.id,
        triggers=["complaint"],
        summary="Synthetic handoff summary",
        **({"tenant_id": tenant_id} if tenant_id is not None else {}),
    )
    db.add(handoff)
    db.flush()
    return {
        "customer": customer,
        "contact": contact,
        "consent": consent,
        "traveller": traveller,
        "conversation": conversation,
        "message": message,
        "inquiry": inquiry,
        "draft": draft,
        "handoff": handoff,
    }


def approve(
    db: Session, *, request_id: Any, reviewer_id: Any, reviewer_role: str = "owner"
) -> ApprovalRequest:
    return ApprovalService().decide(
        db,
        request_id=request_id,
        reviewer_id=reviewer_id,
        reviewer_role=reviewer_role,
        decision="approve",
    )


# --------------------------------------------------------------------------
# Export
# --------------------------------------------------------------------------


def test_export_requires_approval_and_returns_exact_stored_data(db: Session) -> None:
    requester = add_user(db)
    reviewer = add_user(db)
    seeded = seed_customer(db, owner_id=requester.id)
    customer_id = seeded["customer"].id
    service = PrivacyExportService()

    requested = service.request_export(
        db, customer_id=customer_id, requested_by=requester.id, reason="Synthetic request"
    )
    approval = requested.approval
    assert approval.status == "pending"
    assert approval.level == "A1"
    assert requested.counts == {
        "contacts": 1,
        "consents": 1,
        "travellers": 1,
        "conversations": 1,
        "messages": 1,
        "inquiries": 1,
        "message_drafts": 1,
        "conversation_handoffs": 1,
    }
    proposal_text = json.dumps(approval.proposed)
    for marker in PII_MARKERS:
        assert marker not in proposal_text

    with pytest.raises(PrivacyConflictError, match="approved"):
        service.apply_export(db, approval_id=approval.id, actor=Actor.user(reviewer.id))

    approve(db, request_id=approval.id, reviewer_id=reviewer.id)
    result = service.apply_export(db, approval_id=approval.id, actor=Actor.user(reviewer.id))

    assert result.customer_id == customer_id
    assert result.snapshot_digest == requested.snapshot_digest
    assert result.data["customer"]["display_name"] == "Synthetic Privacy Family"
    assert result.data["contacts"][0]["value"] == "+919000000001"
    assert result.data["consents"][0]["status"] == "granted"
    assert result.data["travellers"][0]["passport_no"] == "F7000123"
    assert result.data["messages"][0]["body"] == "Synthetic message body"
    assert result.data["message_drafts"][0]["body"] == "Synthetic draft body"
    assert result.data["conversation_handoffs"][0]["summary"] == "Synthetic handoff summary"

    db.flush()
    audit = db.execute(
        select(AuditLog).where(AuditLog.action == "privacy.customer_exported")
    ).scalar_one()
    assert audit.after is not None
    assert audit.after["approval_id"] == str(approval.id)
    assert audit.after["counts"] == requested.counts
    audit_text = json.dumps(audit.after)
    for marker in PII_MARKERS:
        assert marker not in audit_text


def test_export_rejects_a_stale_snapshot(db: Session) -> None:
    requester = add_user(db)
    reviewer = add_user(db)
    seeded = seed_customer(db, owner_id=requester.id)
    service = PrivacyExportService()
    requested = service.request_export(
        db, customer_id=seeded["customer"].id, requested_by=requester.id
    )
    approve(db, request_id=requested.approval.id, reviewer_id=reviewer.id)

    seeded["customer"].display_name = "Synthetic Changed Name"
    db.flush()

    with pytest.raises(PrivacyConflictError, match="changed"):
        service.apply_export(db, approval_id=requested.approval.id, actor=Actor.user(reviewer.id))


def test_export_request_for_unknown_customer_is_not_found(db: Session) -> None:
    requester = add_user(db)
    with pytest.raises(PrivacyNotFoundError):
        PrivacyExportService().request_export(db, customer_id=uuid4(), requested_by=requester.id)


def test_edited_or_mismatched_approval_is_refused(db: Session) -> None:
    requester = add_user(db)
    reviewer = add_user(db)
    seeded = seed_customer(db, owner_id=requester.id)
    service = PrivacyExportService()
    requested = service.request_export(
        db, customer_id=seeded["customer"].id, requested_by=requester.id
    )
    approval = requested.approval
    changed = dict(approval.proposed)
    changed["counts"] = {**changed["counts"], "messages": 99}
    ApprovalService().decide(
        db,
        request_id=approval.id,
        reviewer_id=reviewer.id,
        reviewer_role="owner",
        decision="edit",
        final=changed,
    )

    with pytest.raises(PrivacyConflictError, match="approved"):
        service.apply_export(db, approval_id=approval.id, actor=Actor.user(reviewer.id))


def test_parse_proposal_validates_digest_and_counts(db: Session) -> None:
    requester = add_user(db)
    seeded = seed_customer(db, owner_id=requester.id)
    snapshot = load_customer_snapshot(db, customer_id=seeded["customer"].id)
    good = proposal_for(snapshot, customer_id=seeded["customer"].id)
    valid = ApprovalRequest(
        action_type="privacy.customer_export",
        subject_type="privacy_export",
        subject_id=seeded["customer"].id,
        level="A1",
        proposed=good,
    )
    assert parse_proposal(valid)[0] == seeded["customer"].id

    bad_digest = ApprovalRequest(
        action_type="privacy.customer_export",
        subject_type="privacy_export",
        subject_id=seeded["customer"].id,
        level="A1",
        proposed={**good, "snapshot_digest": "not-hex"},
    )
    with pytest.raises(PrivacyValidationError, match="digest"):
        parse_proposal(bad_digest)

    bad_counts = ApprovalRequest(
        action_type="privacy.customer_export",
        subject_type="privacy_export",
        subject_id=seeded["customer"].id,
        level="A1",
        proposed={**good, "counts": {"contacts": 1}},
    )
    with pytest.raises(PrivacyValidationError, match="counts"):
        parse_proposal(bad_counts)

    bad_subject = ApprovalRequest(
        action_type="privacy.customer_export",
        subject_type="privacy_export",
        subject_id=uuid4(),
        level="A1",
        proposed=good,
    )
    with pytest.raises(PrivacyValidationError, match="subject"):
        parse_proposal(bad_subject)


# --------------------------------------------------------------------------
# Erasure
# --------------------------------------------------------------------------


def approved_erasure(db: Session, seeded: dict[str, Any]) -> tuple[ApprovalRequest, User, User]:
    requester = add_user(db)
    reviewer = add_user(db)
    requested = PrivacyErasureService().request_erasure(
        db, customer_id=seeded["customer"].id, requested_by=requester.id, reason="Synthetic erasure"
    )
    approval = approve(db, request_id=requested.approval.id, reviewer_id=reviewer.id)
    return approval, requester, reviewer


def test_erasure_anonymises_pii_withdraws_consent_and_keeps_history(db: Session) -> None:
    seeded = seed_customer(db)
    customer_id = seeded["customer"].id
    history = AuditLog(
        actor_type="system", action="synthetic.customer_history", subject_id=customer_id
    )
    db.add(history)
    db.flush()
    approval, _requester, reviewer = approved_erasure(db, seeded)
    service = PrivacyErasureService()

    result = service.apply_erasure(
        db,
        approval_id=approval.id,
        actor=Actor.user(reviewer.id),
        actor_role="owner",
    )
    assert result.already_applied is False
    assert result.customer_id == customer_id
    assert result.counts["messages"] == 1

    db.expire_all()
    customer = db.get(Customer, customer_id)
    assert customer is not None
    assert customer.display_name == f"[erased:{customer.id}]"
    assert customer.segment is None
    assert customer.owner_user_id is None

    contact = db.get(Contact, seeded["contact"].id)
    assert contact is not None
    assert contact.value == f"[erased:{contact.id}]"
    assert contact.value_hash is None
    assert contact.verified is False
    assert contact.language is None

    consent = db.get(Consent, seeded["consent"].id)
    assert consent is not None
    assert consent.status == "withdrawn"
    assert consent.withdrawn_at is not None

    traveller = db.get(Traveller, seeded["traveller"].id)
    assert traveller is not None
    assert traveller.full_name_as_passport is None
    assert traveller.dob is None
    assert traveller.passport_no is None
    assert traveller.passport_expiry is None
    assert traveller.gender is None
    assert traveller.nationality is None
    assert traveller.is_minor is False
    assert traveller.meal_pref is None
    assert traveller.seat_pref is None

    conversation = db.get(Conversation, seeded["conversation"].id)
    assert conversation is not None
    assert conversation.external_thread_id == f"[erased:{conversation.id}]"

    message = db.get(Message, seeded["message"].id)
    assert message is not None
    assert message.body == "[erased]"
    assert message.media_refs == []

    draft = db.get(MessageDraft, seeded["draft"].id)
    assert draft is not None
    assert draft.body == "[erased]"

    handoff = db.get(ConversationHandoff, seeded["handoff"].id)
    assert handoff is not None
    assert handoff.summary == "[erased]"

    inquiry = db.get(Inquiry, seeded["inquiry"].id)
    assert inquiry is not None
    assert inquiry.lost_reason is None

    journal = db.execute(
        select(PrivacyErasure).where(PrivacyErasure.approval_id == approval.id)
    ).scalar_one()
    assert journal.customer_id == customer_id
    assert journal.snapshot_digest == result.snapshot_digest
    assert journal.summary["counts"] == result.counts
    assert journal.applied_by == reviewer.id

    db.flush()
    assert db.get(AuditLog, history.id) is not None
    assert db.get(ApprovalRequest, approval.id) is not None
    audit = db.execute(
        select(AuditLog).where(AuditLog.action == "privacy.customer_erased")
    ).scalar_one()
    assert audit.after is not None
    assert audit.after["approval_id"] == str(approval.id)
    assert audit.after["counts"] == result.counts
    audit_text = json.dumps(audit.after)
    for marker in PII_MARKERS:
        assert marker not in audit_text


def test_erasure_is_idempotent_and_rejects_a_second_approval(db: Session) -> None:
    seeded = seed_customer(db)
    approval, _requester, reviewer = approved_erasure(db, seeded)
    service = PrivacyErasureService()
    first = service.apply_erasure(
        db, approval_id=approval.id, actor=Actor.user(reviewer.id), actor_role="owner"
    )
    second = service.apply_erasure(
        db, approval_id=approval.id, actor=Actor.user(reviewer.id), actor_role="owner"
    )

    assert first.already_applied is False
    assert second.already_applied is True
    assert second.counts == first.counts
    assert db.execute(select(PrivacyErasure)).scalars().all().__len__() == 1
    db.flush()
    audits = (
        db.execute(select(AuditLog).where(AuditLog.action == "privacy.customer_erased"))
        .scalars()
        .all()
    )
    assert len(audits) == 1

    requester = add_user(db)
    other = add_user(db)
    requested = service.request_erasure(
        db, customer_id=seeded["customer"].id, requested_by=requester.id
    )
    approve(db, request_id=requested.approval.id, reviewer_id=other.id)
    with pytest.raises(PrivacyConflictError, match="different approval"):
        service.apply_erasure(
            db,
            approval_id=requested.approval.id,
            actor=Actor.user(other.id),
            actor_role="owner",
        )


def test_erasure_requires_owner_role_and_a_fresh_snapshot(db: Session) -> None:
    seeded = seed_customer(db)
    approval, _requester, reviewer = approved_erasure(db, seeded)
    service = PrivacyErasureService()

    with pytest.raises(PrivacyPermissionError):
        service.apply_erasure(
            db, approval_id=approval.id, actor=Actor.user(reviewer.id), actor_role="agent"
        )

    extra = Message(
        conversation_id=seeded["conversation"].id,
        direction="inbound",
        channel="whatsapp",
        body="Synthetic late message",
        media_refs=[],
        external_id=f"synthetic-msg-{uuid4()}",
        occurred_at=NOW,
    )
    db.add(extra)
    db.flush()

    with pytest.raises(PrivacyConflictError, match="changed"):
        service.apply_erasure(
            db, approval_id=approval.id, actor=Actor.user(reviewer.id), actor_role="owner"
        )
    assert db.execute(select(PrivacyErasure)).scalars().all() == []
    assert db.get(Customer, seeded["customer"].id).display_name == "Synthetic Privacy Family"  # type: ignore[union-attr]


# --------------------------------------------------------------------------
# Retention
# --------------------------------------------------------------------------


def seed_retention_rows(db: Session, *, now: datetime) -> dict[str, Any]:
    seeded = seed_customer(db)
    old = now - timedelta(days=40)
    recent = now - timedelta(days=5)
    old_message = Message(
        conversation_id=seeded["conversation"].id,
        direction="inbound",
        channel="whatsapp",
        body="Synthetic old message",
        media_refs=[],
        external_id=f"synthetic-old-{uuid4()}",
        occurred_at=old,
    )
    recent_message = Message(
        conversation_id=seeded["conversation"].id,
        direction="inbound",
        channel="whatsapp",
        body="Synthetic recent message",
        media_refs=[],
        external_id=f"synthetic-recent-{uuid4()}",
        occurred_at=recent,
    )
    db.add_all([old_message, recent_message])

    old_traveller = Traveller(
        customer_id=seeded["customer"].id,
        full_name_as_passport="SYNTHETIC OLD TRAVELLER",
        passport_no="F7000999",
        updated_at=old,
    )
    recent_traveller = Traveller(
        customer_id=seeded["customer"].id,
        full_name_as_passport="SYNTHETIC RECENT TRAVELLER",
        passport_no="F7000888",
        updated_at=recent,
    )
    db.add_all([old_traveller, recent_traveller])

    old_digest = AnalyticsDigest(
        period_start=old - timedelta(days=1),
        period_end=old,
        body="Synthetic old digest",
        metric_count=1,
        created_at=old,
    )
    recent_digest = AnalyticsDigest(
        period_start=recent - timedelta(days=1),
        period_end=recent,
        body="Synthetic recent digest",
        metric_count=1,
        created_at=recent,
    )
    old_recommendation = AnalyticsRecommendation(
        kind="synthetic_old",
        reason_codes=["old"],
        metric_refs=["m1"],
        created_at=old,
    )
    recent_recommendation = AnalyticsRecommendation(
        kind="synthetic_recent",
        reason_codes=["recent"],
        metric_refs=["m1"],
        created_at=recent,
    )
    db.add_all([old_digest, recent_digest, old_recommendation, recent_recommendation])
    db.flush()
    return {
        **seeded,
        "old_message": old_message,
        "recent_message": recent_message,
        "old_traveller": old_traveller,
        "recent_traveller": recent_traveller,
        "old_digest": old_digest,
        "recent_digest": recent_digest,
        "old_recommendation": old_recommendation,
        "recent_recommendation": recent_recommendation,
    }


def test_retention_fails_closed_without_owner_periods(db: Session) -> None:
    rows = seed_retention_rows(db, now=NOW)
    for message_days, traveller_days, analytics_days in (
        (None, 30, 30),
        (30, None, 30),
        (30, 30, None),
    ):
        service = RetentionService(
            message_days=message_days,
            traveller_days=traveller_days,
            analytics_days=analytics_days,
            clock=ManualClock(NOW),
        )
        with pytest.raises(PrivacyConfigError, match="RETENTION_"):
            service.purge(db)

    assert db.get(Message, rows["old_message"].id) is not None
    assert (
        db.execute(select(AuditLog).where(AuditLog.action == "privacy.retention_purged"))
        .scalars()
        .all()
        == []
    )


def test_retention_purges_only_rows_past_each_owner_period(db: Session) -> None:
    rows = seed_retention_rows(db, now=NOW)
    service = RetentionService(
        message_days=30,
        traveller_days=30,
        analytics_days=30,
        clock=ManualClock(NOW),
    )

    report = service.purge(db)

    assert report.messages_deleted == 1
    assert report.travellers_anonymised == 1
    assert report.analytics_digests_deleted == 1
    assert report.analytics_recommendations_deleted == 1
    assert report.total_touched == 4
    assert report.message_cutoff == NOW - timedelta(days=30)

    db.flush()
    db.expire_all()
    assert db.get(Message, rows["old_message"].id) is None
    assert db.get(Message, rows["recent_message"].id) is not None
    old_traveller = db.get(Traveller, rows["old_traveller"].id)
    assert old_traveller is not None
    assert old_traveller.full_name_as_passport is None
    assert old_traveller.passport_no is None
    recent_traveller = db.get(Traveller, rows["recent_traveller"].id)
    assert recent_traveller is not None
    assert recent_traveller.full_name_as_passport == "SYNTHETIC RECENT TRAVELLER"
    assert db.get(AnalyticsDigest, rows["old_digest"].id) is None
    assert db.get(AnalyticsDigest, rows["recent_digest"].id) is not None
    assert db.get(AnalyticsRecommendation, rows["old_recommendation"].id) is None
    assert db.get(AnalyticsRecommendation, rows["recent_recommendation"].id) is not None

    audit = db.execute(
        select(AuditLog).where(AuditLog.action == "privacy.retention_purged")
    ).scalar_one()
    assert audit.after is not None
    assert audit.after["messages_deleted"] == 1
    assert audit.after["travellers_anonymised"] == 1
    assert audit.after["message_days"] == 30

    second = service.purge(db)
    assert second.total_touched == 0
    assert (
        len(
            db.execute(select(AuditLog).where(AuditLog.action == "privacy.retention_purged"))
            .scalars()
            .all()
        )
        == 1
    )


def test_retention_can_be_scoped_to_one_tenant(db: Session) -> None:
    seeded = seed_retention_rows(db, now=NOW)
    tenant = seeded["customer"].tenant_id
    other = seed_customer(db, tenant_id=uuid4())
    other_old = Message(
        conversation_id=other["conversation"].id,
        direction="inbound",
        channel="whatsapp",
        body="Synthetic other tenant old message",
        media_refs=[],
        external_id=f"synthetic-other-{uuid4()}",
        occurred_at=NOW - timedelta(days=40),
        tenant_id=other["customer"].tenant_id,
    )
    db.add(other_old)
    db.flush()
    service = RetentionService(
        message_days=30,
        traveller_days=30,
        analytics_days=30,
        clock=ManualClock(NOW),
    )

    report = service.purge(db, tenant_id=tenant)

    assert report.messages_deleted == 1
    db.flush()
    assert db.get(Message, seeded["old_message"].id) is None
    assert db.get(Message, other_old.id) is not None


def test_retention_periods_must_be_positive() -> None:
    with pytest.raises(ValueError, match="at least 1"):
        RetentionService(message_days=0, traveller_days=30, analytics_days=30)


# --------------------------------------------------------------------------
# CLI and worker task
# --------------------------------------------------------------------------


def test_cli_fails_closed_without_retention_config(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = Settings(_env_file=None, mode=Mode.TEST)

    def fail_engine(*_args: Any, **_kwargs: Any) -> Any:
        raise AssertionError("database must not be touched without retention config")

    monkeypatch.setattr(privacy_cli, "get_settings", lambda: settings)
    monkeypatch.setattr(privacy_cli, "build_engine", fail_engine)
    assert privacy_cli.main(["retention"]) == 2
    output = capsys.readouterr().out
    assert "NEEDS_CONFIG:" in output
    assert "RETENTION_MESSAGE_DAYS" in output


def test_cli_runs_retention_and_prints_counts(
    db: Session, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    now = datetime.now(UTC)
    rows = seed_retention_rows(db, now=now)
    settings = Settings(
        _env_file=None,
        mode=Mode.TEST,
        retention_message_days=30,
        retention_traveller_days=30,
        retention_analytics_days=30,
    )

    @contextmanager
    def fake_scope(_factory: Any):
        yield db

    monkeypatch.setattr(privacy_cli, "get_settings", lambda: settings)
    monkeypatch.setattr(privacy_cli, "build_engine", lambda *_a, **_k: object())
    monkeypatch.setattr(privacy_cli, "build_session_factory", lambda _engine: object())
    monkeypatch.setattr(privacy_cli, "session_scope", fake_scope)

    assert privacy_cli.main(["retention"]) == 0
    output = capsys.readouterr().out
    assert "messages_deleted=1" in output
    assert "travellers_anonymised=1" in output
    db.flush()
    assert db.get(Message, rows["old_message"].id) is None


def test_worker_task_skips_without_config_and_returns_touched_count(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail_factory() -> Any:
        raise AssertionError("session factory must not be called without retention config")

    unset = Settings(_env_file=None, mode=Mode.TEST)
    monkeypatch.setattr(worker_tasks, "get_settings", lambda: unset)
    monkeypatch.setattr(worker_tasks, "get_session_factory", fail_factory)
    assert worker_tasks.purge_privacy_retention.run() == 0

    now = datetime.now(UTC)
    rows = seed_retention_rows(db, now=now)
    configured = Settings(
        _env_file=None,
        mode=Mode.TEST,
        retention_message_days=30,
        retention_traveller_days=30,
        retention_analytics_days=30,
    )

    @contextmanager
    def fake_scope(_factory: Any):
        yield db

    monkeypatch.setattr(worker_tasks, "get_settings", lambda: configured)
    monkeypatch.setattr(worker_tasks, "get_session_factory", lambda: object())
    monkeypatch.setattr(worker_tasks, "session_scope", fake_scope)
    assert worker_tasks.purge_privacy_retention.run() == 4
    db.flush()
    assert db.get(Message, rows["old_message"].id) is None


# --------------------------------------------------------------------------
# Encryption at rest check
# --------------------------------------------------------------------------


def test_encryption_check_passes_for_orm_written_rows(db: Session) -> None:
    owner = add_user(db)
    seeded = seed_customer(db, owner_id=owner.id)
    db.add(
        User(
            email=f"mfa-{uuid4().hex[:8]}@example.test",
            password_hash="synthetic-hash",
            role="owner",
            mfa_secret="JBSWY3DPEHPK3PXP",
        )
    )
    db.flush()

    columns = {(table, column) for table, column, _type in encrypted_columns()}
    assert {
        ("customers", "display_name"),
        ("contacts", "value"),
        ("travellers", "passport_no"),
        ("travellers", "dob"),
        ("messages", "body"),
        ("message_drafts", "body"),
        ("conversation_handoffs", "summary"),
        ("users", "mfa_secret"),
    } <= columns

    report = check_encryption(db.connection())
    assert report.ok is True
    assert report.columns_checked >= len(columns)
    assert report.rows_checked >= 8
    assert report.findings == ()
    assert seeded["contact"].value == "+919000000001"


def test_encryption_check_reports_tampered_rows_without_values(db: Session) -> None:
    owner = add_user(db)
    seeded = seed_customer(db, owner_id=owner.id)
    second = Contact(
        customer_id=seeded["customer"].id,
        channel="email",
        value="family@example.test",
        is_primary=False,
    )
    db.add(second)
    db.flush()

    db.execute(
        text("UPDATE contacts SET value = :value WHERE id = :id"),
        {"value": "synthetic-plaintext-leak", "id": seeded["contact"].id},
    )
    db.execute(
        text("UPDATE contacts SET value = :value WHERE id = :id"),
        {"value": "enc:v1:not-valid-ciphertext", "id": second.id},
    )

    report = check_encryption(db.connection())

    assert report.ok is False
    reasons = {
        (finding.table, finding.column, finding.row_id): finding.reason
        for finding in report.findings
    }
    assert reasons[("contacts", "value", str(seeded["contact"].id))] == "missing_prefix"
    assert reasons[("contacts", "value", str(second.id))] == "decrypt_failed"
    for finding in report.findings:
        assert "synthetic-plaintext-leak" not in str(finding)
        assert "not-valid-ciphertext" not in str(finding)


def test_encryption_check_cli_reports_summary(
    schema_engine: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    url = schema_engine.url.render_as_string(hide_password=False)

    assert encryption_main(["--database-url", url]) == 0
    output = capsys.readouterr().out
    assert "encrypted column(s)" in output
    assert "0 finding(s)" in output


# --------------------------------------------------------------------------
# API
# --------------------------------------------------------------------------


def login_role(
    login: Any, client: Any, make_user: Any, role: str, email: str | None = None
) -> tuple[Any, str]:
    user = make_user(
        email=email or f"{role}-{uuid4().hex[:8]}@example.test",
        role=role,
        mfa_enrolled=role in {"owner", "admin"},
    )
    code = generate_code(user.mfa_secret) if user.mfa_secret else None
    response = login(client, user, code=code)
    assert response.status_code == 200, response.text
    return user, response.json()["access_token"]


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_api_export_flow(
    auth_client: Any, make_user: Any, login: Any, db_factory: sessionmaker[Session]
) -> None:
    agent, agent_token = login_role(login, auth_client, make_user, "agent")
    _approver, approver_token = login_role(login, auth_client, make_user, "agent")
    with db_factory() as db:
        seeded = seed_customer(db, owner_id=agent.id)
        customer_id = seeded["customer"].id
        db.commit()

    response = auth_client.post(
        f"/privacy/customers/{customer_id}/export",
        json={"reason": "Synthetic customer request"},
        headers=bearer(agent_token),
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "pending"
    assert body["customer_id"] == str(customer_id)
    approval_id = body["approval_id"]

    decision = auth_client.post(
        f"/approvals/{approval_id}/decision",
        json={"decision": "approve"},
        headers=bearer(approver_token),
    )
    assert decision.status_code == 200, decision.text

    applied = auth_client.post(f"/privacy/exports/apply/{approval_id}", headers=bearer(agent_token))
    assert applied.status_code == 200, applied.text
    payload = applied.json()
    assert payload["data"]["customer"]["display_name"] == "Synthetic Privacy Family"
    assert payload["counts"]["messages"] == 1

    # A stale snapshot is a 409 conflict.
    second = auth_client.post(
        f"/privacy/customers/{customer_id}/export",
        json={},
        headers=bearer(agent_token),
    )
    assert second.status_code == 200
    second_id = second.json()["approval_id"]
    assert (
        auth_client.post(
            f"/approvals/{second_id}/decision",
            json={"decision": "approve"},
            headers=bearer(approver_token),
        ).status_code
        == 200
    )
    with db_factory() as db:
        customer = db.get(Customer, customer_id)
        assert customer is not None
        customer.display_name = "Synthetic Changed"
        db.commit()
    stale = auth_client.post(f"/privacy/exports/apply/{second_id}", headers=bearer(agent_token))
    assert stale.status_code == 409
    assert stale.json() == {"error": "privacy_conflict"}


def test_api_export_validation_and_not_found(auth_client: Any, make_user: Any, login: Any) -> None:
    _agent, token = login_role(login, auth_client, make_user, "agent")
    unknown = uuid4()
    missing = auth_client.post(
        f"/privacy/customers/{unknown}/export", json={}, headers=bearer(token)
    )
    assert missing.status_code == 404
    assert missing.json() == {"error": "privacy_not_found"}

    bad_body = auth_client.post(
        f"/privacy/customers/{unknown}/export",
        json={"unexpected": True},
        headers=bearer(token),
    )
    assert bad_body.status_code == 422

    missing_apply = auth_client.post(f"/privacy/exports/apply/{unknown}", headers=bearer(token))
    assert missing_apply.status_code == 404
    assert missing_apply.json() == {"error": "privacy_not_found"}


def test_api_erasure_flow_is_owner_only_and_idempotent(
    auth_client: Any, make_user: Any, login: Any, db_factory: sessionmaker[Session]
) -> None:
    owner_one, owner_one_token = login_role(login, auth_client, make_user, "owner")
    _owner_two, owner_two_token = login_role(login, auth_client, make_user, "owner")
    with db_factory() as db:
        seeded = seed_customer(db, owner_id=owner_one.id)
        customer_id = seeded["customer"].id
        db.commit()

    requested = auth_client.post(
        f"/privacy/customers/{customer_id}/erase",
        json={"reason": "Synthetic erasure request"},
        headers=bearer(owner_one_token),
    )
    assert requested.status_code == 200, requested.text
    approval_id = requested.json()["approval_id"]

    # The requester cannot approve their own request.
    self_approval = auth_client.post(
        f"/approvals/{approval_id}/decision",
        json={"decision": "approve"},
        headers=bearer(owner_one_token),
    )
    assert self_approval.status_code == 403
    assert self_approval.json() == {"error": "self_approval_forbidden"}

    approved = auth_client.post(
        f"/approvals/{approval_id}/decision",
        json={"decision": "approve"},
        headers=bearer(owner_two_token),
    )
    assert approved.status_code == 200, approved.text

    applied = auth_client.post(
        f"/privacy/erasures/apply/{approval_id}", headers=bearer(owner_two_token)
    )
    assert applied.status_code == 200, applied.text
    assert applied.json()["already_applied"] is False

    replay = auth_client.post(
        f"/privacy/erasures/apply/{approval_id}", headers=bearer(owner_two_token)
    )
    assert replay.status_code == 200
    assert replay.json()["already_applied"] is True

    with db_factory() as db:
        customer = db.get(Customer, customer_id)
        assert customer is not None
        assert customer.display_name == f"[erased:{customer.id}]"


def test_api_erasure_denies_non_owner_roles(
    auth_client: Any, make_user: Any, login: Any, audit_rows: Any, db_factory: sessionmaker[Session]
) -> None:
    owner, _owner_token = login_role(login, auth_client, make_user, "owner")
    with db_factory() as db:
        seeded = seed_customer(db, owner_id=owner.id)
        customer_id = seeded["customer"].id
        db.commit()

    for role in ("agent", "accountant", "admin"):
        _user, token = login_role(login, auth_client, make_user, role)
        request = auth_client.post(
            f"/privacy/customers/{customer_id}/erase",
            json={},
            headers=bearer(token),
        )
        assert request.status_code == 403
        assert request.json() == {"error": "permission_denied"}
        apply = auth_client.post(f"/privacy/erasures/apply/{uuid4()}", headers=bearer(token))
        assert apply.status_code == 403
    assert audit_rows("auth.permission_denied")


def test_api_export_denies_roles_without_privacy_export(
    auth_client: Any, make_user: Any, login: Any, audit_rows: Any
) -> None:
    for role in ("accountant", "admin"):
        _user, token = login_role(login, auth_client, make_user, role)
        response = auth_client.post(
            f"/privacy/customers/{uuid4()}/export", json={}, headers=bearer(token)
        )
        assert response.status_code == 403
        assert response.json() == {"error": "permission_denied"}
        apply = auth_client.post(f"/privacy/exports/apply/{uuid4()}", headers=bearer(token))
        assert apply.status_code == 403
    assert audit_rows("auth.permission_denied")


def test_api_erasure_rejects_mismatched_approval(
    auth_client: Any, make_user: Any, login: Any, db_factory: sessionmaker[Session]
) -> None:
    owner_one, owner_one_token = login_role(login, auth_client, make_user, "owner")
    _owner_two, owner_two_token = login_role(login, auth_client, make_user, "owner")
    with db_factory() as db:
        seeded = seed_customer(db, owner_id=owner_one.id)
        customer_id = seeded["customer"].id
        db.commit()

    export_request = auth_client.post(
        f"/privacy/customers/{customer_id}/export",
        json={},
        headers=bearer(owner_one_token),
    )
    assert export_request.status_code == 200
    export_approval = export_request.json()["approval_id"]
    assert (
        auth_client.post(
            f"/approvals/{export_approval}/decision",
            json={"decision": "approve"},
            headers=bearer(owner_two_token),
        ).status_code
        == 200
    )

    mismatch = auth_client.post(
        f"/privacy/erasures/apply/{export_approval}", headers=bearer(owner_two_token)
    )
    assert mismatch.status_code == 409
    assert mismatch.json() == {"error": "privacy_conflict"}
