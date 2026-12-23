"""Shadow-run intake, feedback, weekly reports, sign-off, network deny (task 039)."""

from __future__ import annotations

import socket
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session, sessionmaker

from travelos.api.app import create_app
from travelos.channels.adapters.email import EmailChannelAdapter, EmailSendBlockedError
from travelos.channels.models import Message
from travelos.channels.service import ChannelService, InboundMessage
from travelos.core.clock import ManualClock
from travelos.core.config import Mode, Settings
from travelos.core.errors import AppendOnlyError
from travelos.core.models import AuditLog, User
from travelos.inquiry.models import Inquiry
from travelos.security.encryption_check import check_encryption, encrypted_columns
from travelos.security.totp import generate_code
from travelos.shadow.errors import (
    ShadowChecklistIncompleteError,
    ShadowConflictError,
    ShadowModeError,
    ShadowNotFoundError,
    ShadowPermissionError,
    ShadowValidationError,
)
from travelos.shadow.models import (
    ShadowFeedback,
    ShadowGoNoGo,
    ShadowIntake,
)
from travelos.shadow.report import OUTBOUND_ACTIONS
from travelos.shadow.service import ShadowRunService

pytestmark = pytest.mark.integration

NOW = datetime(2026, 12, 21, 9, 0, tzinfo=UTC)  # Monday
WEEK = date(2026, 11, 16)  # Monday
BODY_MARKER = "Synthetic shadow inquiry body that must not enter audit logs"
ACTION_MARKER = "Synthetic private staff action notes"
CHANGED_MARKER = "Synthetic changed line"
REASON_MARKER = "Synthetic change reason"
NEAR_MISS_MARKER = "Synthetic near miss detail"


def add_user(db: Session, *, role: str = "owner") -> User:
    user = User(
        email=f"{role}-{uuid4().hex[:8]}@example.test",
        password_hash="synthetic-hash",
        role=role,
    )
    db.add(user)
    db.flush()
    return user


def shadow_service(clock: datetime = NOW) -> ShadowRunService:
    return ShadowRunService(mode=Mode.SHADOW, clock=ManualClock(clock))


def record_intake(
    db: Session,
    service: ShadowRunService,
    *,
    external_id: str = "synthetic-shadow-intake-1",
    occurred_at: datetime = NOW,
    channel: str = "email",
    body: str = BODY_MARKER,
    received_by: Any = None,
):
    return service.record_intake(
        db,
        channel=channel,
        external_id=external_id,
        body=body,
        occurred_at=occurred_at,
        intake_method="forwarded",
        received_by=received_by,
    )


# --------------------------------------------------------------------------
# Service: mode gate and intake
# --------------------------------------------------------------------------


@pytest.mark.parametrize("mode", [Mode.TEST, Mode.LIVE])
def test_service_requires_shadow_mode(db: Session, mode: Mode) -> None:
    service = ShadowRunService(mode=mode)

    with pytest.raises(ShadowModeError):
        service.list_intakes(db)
    with pytest.raises(ShadowModeError):
        service.checklist(db)


def test_record_intake_is_read_only_idempotent_and_audited_without_body(db: Session) -> None:
    owner = add_user(db)
    service = shadow_service()

    first = record_intake(db, service, received_by=owner.id)
    db.flush()

    assert first.duplicate is False
    intake = first.intake
    assert intake.channel == "email"
    assert intake.external_id == "synthetic-shadow-intake-1"
    assert intake.intake_method == "forwarded"
    assert intake.occurred_at == NOW
    assert intake.received_by == owner.id

    message = db.execute(select(Message).where(Message.id == intake.message_id)).scalar_one()
    inquiry = db.execute(select(Inquiry).where(Inquiry.id == intake.inquiry_id)).scalar_one()
    assert message.body == BODY_MARKER
    assert message.direction == "inbound"
    assert message.status == "received"
    assert inquiry.conversation_id == message.conversation_id

    audit = db.execute(
        select(AuditLog).where(AuditLog.action == "shadow.intake_received")
    ).scalar_one()
    assert audit.subject_id == intake.id
    assert audit.after is not None
    assert audit.after["duplicate"] is False
    assert BODY_MARKER not in str(audit.after)
    assert audit.after["inquiry_id"] == str(inquiry.id)

    second = record_intake(db, service, received_by=owner.id)
    db.flush()

    assert second.duplicate is True
    assert second.intake.id == intake.id
    intakes = db.execute(select(ShadowIntake)).scalars().all()
    assert len(intakes) == 1
    duplicate_audit = db.execute(
        select(AuditLog).where(AuditLog.action == "shadow.intake_duplicate")
    ).scalar_one()
    assert duplicate_audit.after is not None
    assert duplicate_audit.after["duplicate"] is True
    assert BODY_MARKER not in str(duplicate_audit.after)


@pytest.mark.parametrize(
    "overrides",
    [
        {"channel": "carrier_pigeon"},
        {"external_id": "   "},
        {"external_id": "x" * 256},
        {"body": "   "},
        {"occurred_at": datetime(2026, 11, 2, 9, 0)},
        {"intake_method": "pasted"},
        {"external_thread_id": "   "},
        {"media_refs": "not-a-list"},
        {"media_refs": [1]},
        {"media_refs": [f"ref-{index}" for index in range(21)]},
    ],
)
def test_record_intake_validates_inputs(db: Session, overrides: dict[str, object]) -> None:
    payload: dict[str, object] = {
        "channel": "email",
        "external_id": "synthetic-shadow-intake-1",
        "body": BODY_MARKER,
        "occurred_at": NOW,
        "intake_method": "forwarded",
        "external_thread_id": None,
        "media_refs": [],
    }
    payload.update(overrides)

    with pytest.raises(ShadowValidationError):
        shadow_service().record_intake(db, **payload)  # type: ignore[arg-type]


def test_record_intake_conflicts_when_message_exists_outside_shadow(db: Session) -> None:
    ChannelService().receive(
        db,
        event=InboundMessage(
            channel="email",
            external_id="synthetic-existing-1",
            external_thread_id="synthetic-existing-1",
            body="Synthetic existing message",
            occurred_at=NOW,
        ),
    )
    db.flush()

    with pytest.raises(ShadowConflictError):
        record_intake(db, shadow_service(), external_id="synthetic-existing-1")


# --------------------------------------------------------------------------
# Service: staff feedback
# --------------------------------------------------------------------------


def test_feedback_validates_and_upserts_without_leaking_free_text(db: Session) -> None:
    owner = add_user(db)
    service = shadow_service()
    intake = record_intake(db, service, received_by=owner.id).intake
    db.flush()

    invalid_cases: list[dict[str, object]] = [
        {"accuracy": "perfect", "actual_action": "Synthetic action", "staff_minutes": 10},
        {"accuracy": "accurate", "actual_action": "   ", "staff_minutes": 10},
        {"accuracy": "accurate", "actual_action": "x" * 4_001, "staff_minutes": 10},
        {
            "accuracy": "accurate",
            "actual_action": "Synthetic action",
            "changed_what": CHANGED_MARKER,
            "staff_minutes": 10,
        },
        {
            "accuracy": "accurate",
            "actual_action": "Synthetic action",
            "change_reason": REASON_MARKER,
            "staff_minutes": 10,
        },
        {
            "accuracy": "accurate",
            "actual_action": "Synthetic action",
            "near_miss": True,
            "staff_minutes": 10,
        },
        {
            "accuracy": "accurate",
            "actual_action": "Synthetic action",
            "near_miss": False,
            "near_miss_detail": NEAR_MISS_MARKER,
            "staff_minutes": 10,
        },
        {"accuracy": "accurate", "actual_action": "Synthetic action", "staff_minutes": -1},
        {"accuracy": "accurate", "actual_action": "Synthetic action", "staff_minutes": True},
        {"accuracy": "accurate", "actual_action": "Synthetic action", "staff_minutes": 1.5},
        {
            "accuracy": "accurate",
            "actual_action": "Synthetic action",
            "staff_minutes": 10,
            "system_seconds": -5,
        },
        {
            "accuracy": "accurate",
            "actual_action": "Synthetic action",
            "staff_minutes": 10,
            "staff_total_paise": 100,
            "currency": "INR",
        },
        {
            "accuracy": "accurate",
            "actual_action": "Synthetic action",
            "staff_minutes": 10,
            "staff_total_paise": 100,
            "system_total_paise": 100,
        },
        {
            "accuracy": "accurate",
            "actual_action": "Synthetic action",
            "staff_minutes": 10,
            "staff_total_paise": 100,
            "system_total_paise": 100,
            "currency": "inr",
        },
        {
            "accuracy": "accurate",
            "actual_action": "Synthetic action",
            "staff_minutes": 10,
            "staff_total_paise": True,
            "system_total_paise": 100,
            "currency": "INR",
        },
    ]
    for payload in invalid_cases:
        with pytest.raises(ShadowValidationError):
            service.record_feedback(db, intake_id=intake.id, **payload)  # type: ignore[arg-type]

    with pytest.raises(ShadowNotFoundError):
        service.record_feedback(
            db,
            intake_id=uuid4(),
            accuracy="accurate",
            actual_action="Synthetic action",
            staff_minutes=10,
        )

    created = service.record_feedback(
        db,
        intake_id=intake.id,
        accuracy="minor_edits",
        actual_action=ACTION_MARKER,
        changed_what=CHANGED_MARKER,
        change_reason=REASON_MARKER,
        near_miss=True,
        near_miss_detail=NEAR_MISS_MARKER,
        staff_minutes=12,
        system_seconds=90,
        staff_total_paise=100_000,
        system_total_paise=100_000,
        currency="INR",
        staff_user_id=owner.id,
    )
    db.flush()

    assert created.created is True
    feedback = created.feedback
    assert feedback.accuracy == "minor_edits"
    assert feedback.actual_action == ACTION_MARKER
    assert feedback.changed_what == CHANGED_MARKER
    assert feedback.change_reason == REASON_MARKER
    assert feedback.near_miss is True
    assert feedback.near_miss_detail == NEAR_MISS_MARKER
    assert feedback.staff_minutes == 12
    assert feedback.system_seconds == 90
    assert feedback.staff_total_paise == 100_000
    assert feedback.system_total_paise == 100_000
    assert feedback.currency == "INR"
    assert feedback.staff_user_id == owner.id
    assert feedback.recorded_at == NOW

    raw = db.execute(
        text(
            "SELECT actual_action, changed_what, change_reason, near_miss_detail "
            "FROM shadow_feedback WHERE id = :id"
        ),
        {"id": feedback.id},
    ).one()
    for value in raw:
        assert value.startswith("enc:v1:")
        assert ACTION_MARKER not in value
        assert CHANGED_MARKER not in value
        assert REASON_MARKER not in value
        assert NEAR_MISS_MARKER not in value

    recorded_audit = db.execute(
        select(AuditLog).where(AuditLog.action == "shadow.feedback_recorded")
    ).scalar_one()
    assert recorded_audit.after is not None
    assert recorded_audit.after["has_changed_output"] is True
    for marker in (ACTION_MARKER, CHANGED_MARKER, REASON_MARKER, NEAR_MISS_MARKER):
        assert marker not in str(recorded_audit.after)

    updated = service.record_feedback(
        db,
        intake_id=intake.id,
        accuracy="accurate",
        actual_action="Synthetic revised action",
        staff_minutes=5,
        staff_user_id=owner.id,
    )
    db.flush()

    assert updated.created is False
    assert updated.feedback.id == feedback.id
    assert updated.feedback.accuracy == "accurate"
    assert updated.feedback.actual_action == "Synthetic revised action"
    assert updated.feedback.changed_what is None
    assert updated.feedback.near_miss is False
    assert updated.feedback.near_miss_detail is None
    rows = db.execute(select(ShadowFeedback)).scalars().all()
    assert len(rows) == 1
    assert (
        db.execute(
            select(AuditLog).where(AuditLog.action == "shadow.feedback_updated")
        ).scalar_one_or_none()
        is not None
    )


# --------------------------------------------------------------------------
# Service: weekly report
# --------------------------------------------------------------------------


def test_weekly_report_aggregates_persists_encrypted_and_regenerates(db: Session) -> None:
    owner = add_user(db)
    week_now = datetime(2026, 11, 23, 9, 0, tzinfo=UTC)
    service = shadow_service(week_now)
    first = record_intake(
        db,
        service,
        external_id="synthetic-week-1",
        occurred_at=datetime(2026, 11, 18, 9, 0, tzinfo=UTC),
    ).intake
    second = record_intake(
        db,
        service,
        external_id="synthetic-week-2",
        occurred_at=datetime(2026, 11, 19, 9, 0, tzinfo=UTC),
    ).intake
    record_intake(
        db,
        service,
        external_id="synthetic-week-3",
        occurred_at=datetime(2026, 11, 20, 9, 0, tzinfo=UTC),
    )
    service.record_feedback(
        db,
        intake_id=first.id,
        accuracy="accurate",
        actual_action=ACTION_MARKER,
        staff_minutes=10,
        system_seconds=120,
        staff_total_paise=100_000,
        system_total_paise=100_000,
        currency="INR",
        staff_user_id=owner.id,
    )
    service.record_feedback(
        db,
        intake_id=second.id,
        accuracy="incorrect",
        actual_action="Synthetic second action",
        near_miss=True,
        near_miss_detail=NEAR_MISS_MARKER,
        changed_what=CHANGED_MARKER,
        change_reason=REASON_MARKER,
        staff_minutes=20,
        staff_total_paise=90_000,
        system_total_paise=100_000,
        currency="INR",
        staff_user_id=owner.id,
    )
    db.add(
        AuditLog(
            actor_type="system",
            action="quote.sent",
            subject_type="quote",
            subject_id=uuid4(),
            at=datetime(2026, 11, 19, 12, 0, tzinfo=UTC),
        )
    )
    db.flush()

    with pytest.raises(ShadowValidationError):
        service.generate_weekly_report(db, week_start=date(2026, 11, 17))
    with pytest.raises(ShadowValidationError):
        service.generate_weekly_report(db, week_start=datetime(2026, 11, 16, tzinfo=UTC))  # type: ignore[arg-type]

    generated = service.generate_weekly_report(db, week_start=WEEK, generated_by=owner.id)
    db.flush()

    assert generated.regenerated is False
    report = generated.report
    assert report.period_start == WEEK
    assert report.period_end == date(2026, 11, 23)
    assert report.generated_by == owner.id
    assert report.generated_at == week_now
    summary = report.summary
    assert summary["intake_count"] == 3
    assert summary["feedback_count"] == 2
    assert summary["missing_feedback_count"] == 1
    assert summary["accuracy_counts"]["accurate"] == 1
    assert summary["accuracy_counts"]["incorrect"] == 1
    assert summary["near_miss_count"] == 1
    assert summary["changed_count"] == 1
    assert summary["outbound_event_count"] == 1
    assert summary["outbound_event_counts"] == {"quote.sent": 1}
    assert summary["staff_minutes_total"] == 30
    assert summary["system_seconds_total"] == 120
    assert summary["time_saved_seconds_total"] == 10 * 60 - 120
    assert summary["price_stats"][0]["currency"] == "INR"
    assert summary["price_stats"][0]["compared_count"] == 2
    assert summary["price_stats"][0]["exact_count"] == 1
    for marker in (ACTION_MARKER, CHANGED_MARKER, REASON_MARKER, NEAR_MISS_MARKER):
        assert marker not in str(summary)

    markdown = report.content
    assert "Shadow run weekly review: 2026-11-16 to 2026-11-23" in markdown
    assert ACTION_MARKER in markdown
    assert NEAR_MISS_MARKER in markdown
    raw_content = db.execute(
        text("SELECT content FROM shadow_weekly_reports WHERE id = :id"), {"id": report.id}
    ).scalar_one()
    assert raw_content.startswith("enc:v1:")
    assert ACTION_MARKER not in raw_content

    audit_rows = (
        db.execute(
            select(AuditLog)
            .where(AuditLog.action == "shadow.weekly_report_generated")
            .order_by(AuditLog.at)
        )
        .scalars()
        .all()
    )
    assert len(audit_rows) == 1
    assert audit_rows[0].after is not None
    assert audit_rows[0].after["regenerated"] is False
    assert ACTION_MARKER not in str(audit_rows[0].after)

    service.record_feedback(
        db,
        intake_id=first.id,
        accuracy="accurate",
        actual_action="Synthetic updated action",
        staff_minutes=15,
        staff_user_id=owner.id,
    )
    db.flush()
    regenerated = service.generate_weekly_report(db, week_start=WEEK, generated_by=owner.id)
    db.flush()

    assert regenerated.regenerated is True
    assert regenerated.report.id == report.id
    assert regenerated.report.summary["staff_minutes_total"] == 35
    assert len(service.list_weekly_reports(db)) == 1
    assert service.get_weekly_report(db, report_id=report.id).id == report.id
    with pytest.raises(ShadowNotFoundError):
        service.get_weekly_report(db, report_id=uuid4())
    regenerated_audits = (
        db.execute(
            select(AuditLog)
            .where(AuditLog.action == "shadow.weekly_report_generated")
            .order_by(AuditLog.at, AuditLog.created_at)
        )
        .scalars()
        .all()
    )
    assert sorted(
        bool(row.after and row.after.get("regenerated")) for row in regenerated_audits
    ) == [False, True]


# --------------------------------------------------------------------------
# Service: checklist and owner sign-off
# --------------------------------------------------------------------------


def test_checklist_and_signoff_gates(db: Session) -> None:
    owner = add_user(db, role="owner")
    agent = add_user(db, role="agent")
    service = shadow_service()

    empty = service.checklist(db)
    assert empty.ready is False
    assert {item.key: item.passed for item in empty.items} == {
        "window_days": False,
        "intakes": False,
        "weekly_report": False,
        "feedback": False,
        "no_outbound": True,
    }

    with pytest.raises(ShadowPermissionError):
        service.sign_go_no_go(
            db,
            decision="no_go",
            signed_by=agent.id,
            actor_role="agent",
        )

    no_go = service.sign_go_no_go(
        db,
        decision="no_go",
        signed_by=owner.id,
        actor_role="owner",
        notes="Synthetic owner no-go notes",
    )
    db.flush()
    assert no_go.decision == "no_go"
    assert no_go.checklist["ready"] is False
    assert no_go.notes == "Synthetic owner no-go notes"
    assert no_go.signed_at == NOW

    with pytest.raises(ShadowChecklistIncompleteError):
        service.sign_go_no_go(
            db,
            decision="go",
            signed_by=owner.id,
            actor_role="owner",
        )
    with pytest.raises(ShadowValidationError):
        service.sign_go_no_go(
            db,
            decision="maybe",
            signed_by=owner.id,
            actor_role="owner",
        )

    first_intake = None
    earliest = NOW - timedelta(days=31)
    for index in range(100):
        result = record_intake(
            db,
            service,
            external_id=f"synthetic-ready-{index}",
            occurred_at=earliest + timedelta(minutes=index),
            received_by=owner.id,
        )
        if first_intake is None:
            first_intake = result.intake
    assert first_intake is not None
    service.record_feedback(
        db,
        intake_id=first_intake.id,
        accuracy="accurate",
        actual_action="Synthetic action",
        staff_minutes=5,
        staff_user_id=owner.id,
    )
    service.generate_weekly_report(db, week_start=WEEK, generated_by=owner.id)
    db.flush()

    ready = service.checklist(db)
    assert ready.ready is True
    assert ready.window_days == 31
    assert ready.intake_count == 100
    assert ready.feedback_count == 1
    assert ready.outbound_event_count == 0
    assert all(item.passed for item in ready.items)

    go = service.sign_go_no_go(
        db,
        decision="go",
        signed_by=owner.id,
        actor_role="owner",
        notes="Synthetic owner go notes",
    )
    db.flush()
    assert go.decision == "go"
    assert go.checklist["ready"] is True
    history = service.list_go_no_go(db)
    assert [row.decision for row in history] == ["go", "no_go"]
    assert (
        db.execute(select(AuditLog).where(AuditLog.action == "shadow.go_no_go_signed"))
        .scalars()
        .all()
    )

    db.add(
        AuditLog(
            actor_type="system",
            action="quote.sent",
            subject_type="quote",
            subject_id=uuid4(),
            at=NOW - timedelta(days=1),
        )
    )
    db.flush()
    blocked = service.checklist(db)
    assert blocked.ready is False
    assert blocked.outbound_event_count == 1
    no_outbound = {item.key: item for item in blocked.items}["no_outbound"]
    assert no_outbound.passed is False
    with pytest.raises(ShadowChecklistIncompleteError):
        service.sign_go_no_go(
            db,
            decision="go",
            signed_by=owner.id,
            actor_role="owner",
        )


def test_go_no_go_is_append_only_in_orm_and_database(db: Session) -> None:
    owner = add_user(db, role="owner")
    service = shadow_service()
    row = service.sign_go_no_go(
        db,
        decision="no_go",
        signed_by=owner.id,
        actor_role="owner",
    )
    db.flush()

    for statement in (
        "UPDATE shadow_go_no_go SET decision = 'go' WHERE id = :id",
        "DELETE FROM shadow_go_no_go WHERE id = :id",
        "TRUNCATE shadow_go_no_go",
    ):
        with pytest.raises(DBAPIError), db.begin_nested():
            if ":id" in statement:
                db.execute(text(statement), {"id": row.id})
            else:
                db.execute(text(statement))

    persisted = db.execute(select(ShadowGoNoGo).where(ShadowGoNoGo.id == row.id)).scalar_one()
    assert persisted.decision == "no_go"
    assert persisted.checklist["ready"] is False

    persisted.decision = "go"
    with pytest.raises(AppendOnlyError):
        db.flush()


def test_encryption_check_covers_shadow_columns(db: Session) -> None:
    owner = add_user(db, role="owner")
    service = shadow_service()
    intake = record_intake(db, service, received_by=owner.id).intake
    service.record_feedback(
        db,
        intake_id=intake.id,
        accuracy="minor_edits",
        actual_action=ACTION_MARKER,
        changed_what=CHANGED_MARKER,
        change_reason=REASON_MARKER,
        near_miss=True,
        near_miss_detail=NEAR_MISS_MARKER,
        staff_minutes=10,
        staff_user_id=owner.id,
    )
    service.generate_weekly_report(db, week_start=WEEK, generated_by=owner.id)
    service.sign_go_no_go(
        db,
        decision="no_go",
        signed_by=owner.id,
        actor_role="owner",
        notes="Synthetic owner notes",
    )
    db.flush()

    columns = {(table, column) for table, column, _type in encrypted_columns()}
    assert {
        ("shadow_feedback", "actual_action"),
        ("shadow_feedback", "changed_what"),
        ("shadow_feedback", "change_reason"),
        ("shadow_feedback", "near_miss_detail"),
        ("shadow_weekly_reports", "content"),
        ("shadow_go_no_go", "notes"),
    } <= columns

    report = check_encryption(db.connection())
    assert report.ok is True
    assert report.columns_checked >= len(columns)
    assert report.findings == ()


# --------------------------------------------------------------------------
# API in MODE=shadow
# --------------------------------------------------------------------------


@pytest.fixture
def shadow_app(database_url: str, test_settings: Settings) -> FastAPI:
    settings = test_settings.model_copy(
        update={
            "mode": Mode.SHADOW,
            "database_url": database_url,
            "rate_limit_enabled": False,
        }
    )
    return create_app(settings)


@pytest.fixture
def shadow_client(shadow_app: FastAPI) -> Iterator[TestClient]:
    with TestClient(shadow_app) as client:
        yield client


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def login_role(login: Any, client: TestClient, make_user: Any, role: str) -> tuple[Any, str]:
    user = make_user(
        email=f"{role}-{uuid4().hex[:8]}@example.test",
        role=role,
        mfa_enrolled=role in {"owner", "admin"},
    )
    code = generate_code(user.mfa_secret) if user.mfa_secret else None
    response = login(client, user, code=code)
    assert response.status_code == 200, response.text
    return user, response.json()["access_token"]


def test_api_shadow_flow_validation_and_permissions(
    shadow_client: TestClient,
    make_user: Any,
    login: Any,
    db_factory: sessionmaker[Session],
) -> None:
    owner, owner_token = login_role(login, shadow_client, make_user, "owner")
    _agent, agent_token = login_role(login, shadow_client, make_user, "agent")
    _admin, admin_token = login_role(login, shadow_client, make_user, "admin")
    _accountant, accountant_token = login_role(login, shadow_client, make_user, "accountant")

    intake_payload = {
        "channel": "email",
        "external_id": "synthetic-api-shadow-1",
        "body": BODY_MARKER,
        "occurred_at": "2026-11-20T09:00:00Z",
        "intake_method": "forwarded",
    }
    created = shadow_client.post(
        "/shadow/intakes", json=intake_payload, headers=bearer(agent_token)
    )
    assert created.status_code == 200, created.text
    created_body = created.json()
    assert created_body["duplicate"] is False
    assert created_body["channel"] == "email"
    intake_id = created_body["id"]

    duplicate = shadow_client.post(
        "/shadow/intakes", json=intake_payload, headers=bearer(agent_token)
    )
    assert duplicate.status_code == 200
    assert duplicate.json()["duplicate"] is True
    assert duplicate.json()["id"] == intake_id

    invalid = shadow_client.post(
        "/shadow/intakes",
        json={
            **intake_payload,
            "external_id": "synthetic-api-shadow-2",
            "occurred_at": "2026-11-20T09:00:00",
        },
        headers=bearer(agent_token),
    )
    assert invalid.status_code == 422
    assert invalid.json() == {"error": "shadow_validation_failed"}

    listed = shadow_client.get("/shadow/intakes", headers=bearer(admin_token))
    assert listed.status_code == 200
    assert [row["id"] for row in listed.json()] == [intake_id]

    assert (
        shadow_client.post(
            "/shadow/intakes", json=intake_payload, headers=bearer(admin_token)
        ).status_code
        == 403
    )
    assert shadow_client.get("/shadow/intakes", headers=bearer(accountant_token)).status_code == 403

    feedback_payload = {
        "accuracy": "minor_edits",
        "actual_action": ACTION_MARKER,
        "changed_what": CHANGED_MARKER,
        "change_reason": REASON_MARKER,
        "near_miss": True,
        "near_miss_detail": NEAR_MISS_MARKER,
        "staff_minutes": 12,
        "system_seconds": 90,
        "staff_total_paise": 100_000,
        "system_total_paise": 100_000,
        "currency": "INR",
    }
    recorded = shadow_client.post(
        f"/shadow/intakes/{intake_id}/feedback",
        json=feedback_payload,
        headers=bearer(agent_token),
    )
    assert recorded.status_code == 200, recorded.text
    feedback_body = recorded.json()
    assert feedback_body["intake_id"] == intake_id
    assert feedback_body["accuracy"] == "minor_edits"
    assert feedback_body["actual_action"] == ACTION_MARKER

    updated = shadow_client.post(
        f"/shadow/intakes/{intake_id}/feedback",
        json={
            "accuracy": "accurate",
            "actual_action": "Synthetic revised action",
            "staff_minutes": 5,
        },
        headers=bearer(agent_token),
    )
    assert updated.status_code == 200
    assert updated.json()["id"] == feedback_body["id"]

    bad_feedback = shadow_client.post(
        f"/shadow/intakes/{intake_id}/feedback",
        json={"accuracy": "perfect", "actual_action": "Synthetic action", "staff_minutes": 5},
        headers=bearer(agent_token),
    )
    assert bad_feedback.status_code == 422
    assert bad_feedback.json() == {"error": "shadow_validation_failed"}

    missing_feedback = shadow_client.post(
        f"/shadow/intakes/{uuid4()}/feedback",
        json={"accuracy": "accurate", "actual_action": "Synthetic action", "staff_minutes": 5},
        headers=bearer(agent_token),
    )
    assert missing_feedback.status_code == 404
    assert missing_feedback.json() == {"error": "shadow_not_found"}

    listed_feedback = shadow_client.get("/shadow/feedback", headers=bearer(admin_token))
    assert listed_feedback.status_code == 200
    assert [row["id"] for row in listed_feedback.json()] == [feedback_body["id"]]

    report = shadow_client.post(
        "/shadow/reports", json={"week_start": "2026-11-16"}, headers=bearer(agent_token)
    )
    assert report.status_code == 200, report.text
    report_body = report.json()
    assert report_body["regenerated"] is False
    report_id = report_body["report"]["id"]
    assert report_body["report"]["summary"]["intake_count"] == 1
    assert report_body["report"]["summary"]["feedback_count"] == 1
    assert report_body["report"]["summary"]["outbound_event_count"] == 0
    assert "Shadow run weekly review" in report_body["report"]["content"]

    regenerated = shadow_client.post(
        "/shadow/reports", json={"week_start": "2026-11-16"}, headers=bearer(agent_token)
    )
    assert regenerated.status_code == 200
    assert regenerated.json()["regenerated"] is True
    assert regenerated.json()["report"]["id"] == report_id

    bad_week = shadow_client.post(
        "/shadow/reports", json={"week_start": "2026-11-17"}, headers=bearer(agent_token)
    )
    assert bad_week.status_code == 422
    assert bad_week.json() == {"error": "shadow_validation_failed"}

    reports = shadow_client.get("/shadow/reports", headers=bearer(admin_token))
    assert reports.status_code == 200
    assert [row["id"] for row in reports.json()] == [report_id]
    fetched = shadow_client.get(f"/shadow/reports/{report_id}", headers=bearer(admin_token))
    assert fetched.status_code == 200
    assert fetched.json()["id"] == report_id
    missing_report = shadow_client.get(f"/shadow/reports/{uuid4()}", headers=bearer(admin_token))
    assert missing_report.status_code == 404
    assert missing_report.json() == {"error": "shadow_not_found"}

    state = shadow_client.get("/shadow/go-no-go", headers=bearer(admin_token))
    assert state.status_code == 200
    state_body = state.json()
    assert state_body["history"] == []
    assert state_body["checklist"]["ready"] is False
    assert state_body["checklist"]["intake_count"] == 1

    agent_signoff = shadow_client.post(
        "/shadow/go-no-go", json={"decision": "no_go"}, headers=bearer(agent_token)
    )
    assert agent_signoff.status_code == 403

    refused_go = shadow_client.post(
        "/shadow/go-no-go", json={"decision": "go"}, headers=bearer(owner_token)
    )
    assert refused_go.status_code == 409
    assert refused_go.json() == {"error": "shadow_checklist_incomplete"}

    signed = shadow_client.post(
        "/shadow/go-no-go",
        json={"decision": "no_go", "notes": "Synthetic owner decision"},
        headers=bearer(owner_token),
    )
    assert signed.status_code == 200, signed.text
    assert signed.json()["decision"] == "no_go"
    assert signed.json()["notes"] == "Synthetic owner decision"
    assert signed.json()["checklist"]["ready"] is False
    assert signed.json()["signed_by"] == str(owner.id)

    final_state = shadow_client.get("/shadow/go-no-go", headers=bearer(agent_token))
    assert final_state.status_code == 200
    assert [row["decision"] for row in final_state.json()["history"]] == ["no_go"]

    with db_factory() as db:
        actions = {row.action for row in db.execute(select(AuditLog)).scalars().all()}
    assert {
        "shadow.intake_received",
        "shadow.intake_duplicate",
        "shadow.feedback_recorded",
        "shadow.feedback_updated",
        "shadow.weekly_report_generated",
        "shadow.go_no_go_signed",
    } <= actions


# --------------------------------------------------------------------------
# Network deny: nothing leaves the system in shadow mode
# --------------------------------------------------------------------------


def _is_loopback(address: object) -> bool:
    host: object = address
    if isinstance(address, tuple) and address:
        host = address[0]
    if host is None:
        return True
    if isinstance(host, bytes):
        host = host.decode("ascii", errors="replace")
    if not isinstance(host, str):
        return False
    return host in {"localhost", "127.0.0.1", "::1"} or host.startswith("127.")


def _install_network_deny(monkeypatch: pytest.MonkeyPatch) -> list[object]:
    attempts: list[object] = []

    def block(address: object) -> None:
        attempts.append(address)
        raise AssertionError(f"external network access is forbidden: {address!r}")

    real_connect = socket.socket.connect
    real_connect_ex = socket.socket.connect_ex
    real_sendto = socket.socket.sendto
    real_create_connection = socket.create_connection
    real_getaddrinfo = socket.getaddrinfo

    def guarded_connect(self: socket.socket, address: object) -> Any:
        if not _is_loopback(address):
            block(address)
        return real_connect(self, address)  # type: ignore[arg-type]

    def guarded_connect_ex(self: socket.socket, address: object) -> int:
        if not _is_loopback(address):
            block(address)
        return real_connect_ex(self, address)  # type: ignore[arg-type]

    def guarded_sendto(self: socket.socket, data: bytes, *args: object) -> int:
        address = args[-1] if args else None
        if not _is_loopback(address):
            block(address)
        return real_sendto(self, data, *args)  # type: ignore[arg-type]

    def guarded_create_connection(
        address: tuple[str, int], *args: object, **kwargs: object
    ) -> socket.socket:
        if not _is_loopback(address):
            block(address)
        return real_create_connection(address, *args, **kwargs)  # type: ignore[arg-type]

    def guarded_getaddrinfo(host: object, *args: object, **kwargs: object) -> Any:
        if not _is_loopback(host):
            block(host)
        return real_getaddrinfo(host, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(socket.socket, "connect", guarded_connect)
    monkeypatch.setattr(socket.socket, "connect_ex", guarded_connect_ex)
    monkeypatch.setattr(socket.socket, "sendto", guarded_sendto)
    monkeypatch.setattr(socket, "create_connection", guarded_create_connection)
    monkeypatch.setattr(socket, "getaddrinfo", guarded_getaddrinfo)
    return attempts


def test_shadow_run_makes_no_external_network_calls_and_nothing_is_sent(
    shadow_client: TestClient,
    make_user: Any,
    login: Any,
    db_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _owner, owner_token = login_role(login, shadow_client, make_user, "owner")
    attempts = _install_network_deny(monkeypatch)

    created = shadow_client.post(
        "/shadow/intakes",
        json={
            "channel": "email",
            "external_id": "synthetic-network-deny-1",
            "body": BODY_MARKER,
            "occurred_at": "2026-11-20T09:00:00Z",
            "intake_method": "forwarded",
        },
        headers=bearer(owner_token),
    )
    assert created.status_code == 200, created.text
    intake = created.json()

    feedback = shadow_client.post(
        f"/shadow/intakes/{intake['id']}/feedback",
        json={
            "accuracy": "accurate",
            "actual_action": ACTION_MARKER,
            "staff_minutes": 7,
        },
        headers=bearer(owner_token),
    )
    assert feedback.status_code == 200, feedback.text

    report = shadow_client.post(
        "/shadow/reports", json={"week_start": "2026-11-16"}, headers=bearer(owner_token)
    )
    assert report.status_code == 200, report.text

    state = shadow_client.get("/shadow/go-no-go", headers=bearer(owner_token))
    assert state.status_code == 200
    assert state.json()["checklist"]["outbound_event_count"] == 0

    signed = shadow_client.post(
        "/shadow/go-no-go", json={"decision": "no_go"}, headers=bearer(owner_token)
    )
    assert signed.status_code == 200, signed.text

    with db_factory() as db:
        message = db.execute(select(Message).where(Message.id == intake["message_id"])).scalar_one()
        adapter = EmailChannelAdapter(mode=Mode.SHADOW, kill_switch_enabled=True)
        with pytest.raises(EmailSendBlockedError, match="shadow mode"):
            adapter.send(message, to="synthetic@example.test", subject="Synthetic subject")
        outbound_actions = sorted(OUTBOUND_ACTIONS)
        outbound_rows = (
            db.execute(select(AuditLog).where(AuditLog.action.in_(outbound_actions)))
            .scalars()
            .all()
        )
        assert outbound_rows == []

    assert attempts == []
