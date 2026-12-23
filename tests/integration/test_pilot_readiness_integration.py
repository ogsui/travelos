"""Pilot live-enablement readiness, staging, rollback and monitoring (task 040)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session, sessionmaker

from travelos.api.app import create_app
from travelos.approval.errors import PolicyViolationError
from travelos.approval.matrix import CATALOG, AutonomyLevel, Decision, resolve, validate_level
from travelos.core.config import Mode, Settings
from travelos.core.errors import AppendOnlyError
from travelos.core.models import AuditLog, AutonomyPolicy, FeatureFlag, User
from travelos.observability.models import OpsAlert, OpsDrill
from travelos.pilot.checklist import GO_LIVE_ITEMS
from travelos.pilot.errors import (
    PilotConflictError,
    PilotPermissionError,
    PilotReadinessError,
    PilotValidationError,
)
from travelos.pilot.models import PilotChannelStage, PilotGoLiveChecklist
from travelos.pilot.service import PilotService
from travelos.pilot.startup import assert_live_ready
from travelos.security.encryption import StaticKeyProvider, set_key_provider
from travelos.security.totp import generate_code
from travelos.shadow.models import ShadowGoNoGo

pytestmark = pytest.mark.integration

NOW = datetime(2026, 12, 23, 9, 0, tzinfo=UTC)
CHANNEL = "email"
OUTBOUND_ACTIONS = (
    "quote.sent",
    "channel.outbound_sent",
    "social.post_published",
    "seo.page_published",
    "postsale.testimonial_published",
)


def add_user(db: Session, *, role: str = "owner") -> User:
    user = User(
        email=f"{role}-{uuid4().hex[:8]}@example.test",
        password_hash="synthetic-hash",
        role=role,
    )
    db.add(user)
    db.flush()
    return user


def evidence() -> dict[str, str]:
    return {item.key: f"synthetic-ref-{item.key}" for item in GO_LIVE_ITEMS}


def scope() -> dict[str, str]:
    return {
        "channel": CHANNEL,
        "product_reference": "synthetic-scope-product-doc",
        "staff_reference": "synthetic-scope-staff-roster",
        "owner_reference": "synthetic-owner-scope-approval",
    }


def seed_readiness(db: Session, owner: User, *, signed: bool = True) -> PilotService:
    """Create every prerequisite with obviously synthetic evidence references."""

    db.add(
        ShadowGoNoGo(
            decision="go",
            checklist={"ready": True, "outbound_event_count": 0},
            signed_by=owner.id,
            signed_at=NOW - timedelta(days=1),
        )
    )
    db.add(
        OpsDrill(
            kind="rollback",
            digest="rollback:synthetic-plan-v1",
            status="passed",
            external_ref="synthetic-rollback-rehearsal-ref",
            performed_by_role="owner",
        )
    )
    db.add(
        OpsDrill(
            kind="backup_restore",
            digest="synthetic-backup-2026-12-22",
            status="passed",
            external_ref="restored:synthetic-backup-2026-12-22",
            performed_by_role="system",
        )
    )
    for action, spec in CATALOG.items():
        db.add(AutonomyPolicy(action_type=action, level=spec.default_level.value))
    db.add(
        FeatureFlag(
            key=CHANNEL,
            value={"enabled": True},
            scope="global",
            updated_by=owner.id,
        )
    )
    db.add(
        PilotChannelStage(
            channel=CHANNEL,
            stage_order=1,
            status="enabled",
            evidence_ref="synthetic-owner-enabled-email",
            decided_by=owner.id,
            decided_at=NOW - timedelta(hours=2),
        )
    )
    db.flush()
    service = PilotService(db, clock=lambda: NOW)
    if signed:
        service.sign_checklist(evidence(), scope(), actor_id=owner.id, actor_role="owner")
        db.flush()
    return service


def live_settings(database_url: str) -> Settings:
    return Settings(
        _env_file=None,
        mode=Mode.LIVE,
        live_confirmed=True,
        database_url=database_url,
        redis_url="redis://redis:6379/0",
        public_base_url="https://travelos.example.test",
        secret_key="b" * 40,
        encryption_key="MDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDA=",
        llm_provider_chain=["openai"],
        llm_openai_api_key="sk-synthetic-not-a-real-key",
        llm_openai_model="owner-selected-model",
        llm_daily_budget_paise=1,
        rate_limit_enabled=False,
        kill_switches={"email": True},
    )


# --------------------------------------------------------------------------
# Pure-policy verification in staging
# --------------------------------------------------------------------------


def test_all_locked_actions_resolve_below_auto_in_staging(db: Session) -> None:
    locked = [spec for spec in CATALOG.values() if spec.locked]
    assert len(locked) >= 10
    for spec in locked:
        decision = resolve(spec.action_type, level=spec.default_level.value)
        assert decision.decision in {Decision.DENY, Decision.NEEDS_APPROVAL}, spec.action_type
        assert decision.locked is True
        assert decision.max_level is spec.default_level
        assert decision.may_act is False

        # An owner policy cannot raise a LOCKED action above its catalogue default.
        with pytest.raises(PolicyViolationError):
            validate_level(spec, AutonomyLevel("A2"))
    db.rollback()


def test_every_catalogue_action_resolves_to_needs_approval_or_deny_at_a1(db: Session) -> None:
    for spec in CATALOG.values():
        decision = resolve(spec.action_type, level="A1")
        assert decision.decision in {Decision.DENY, Decision.NEEDS_APPROVAL}, spec.action_type
    db.rollback()


# --------------------------------------------------------------------------
# Service: readiness gates
# --------------------------------------------------------------------------


def test_readiness_fails_closed_on_fresh_database(db: Session) -> None:
    report = PilotService(db).readiness()
    assert report.ready is False
    assert "accountant_tax_templates" in report.missing
    assert "shadow_go_no_go_signed" in report.missing
    assert "rollback_rehearsed" in report.missing
    assert "autonomy_policies_seeded" in report.missing
    with pytest.raises(PilotReadinessError):
        PilotService(db).assert_live_ready()


def test_sign_checklist_requires_owner_and_complete_evidence(db: Session) -> None:
    owner = add_user(db, role="owner")
    agent = add_user(db, role="agent")
    service = PilotService(db, clock=lambda: NOW)

    with pytest.raises(PilotPermissionError):
        service.sign_checklist(evidence(), scope(), actor_id=agent.id, actor_role="agent")
    with pytest.raises(PilotValidationError):
        service.sign_checklist(
            {"accountant_tax_templates": "synthetic-ref"},
            scope(),
            actor_id=owner.id,
            actor_role="owner",
        )
    with pytest.raises(PilotValidationError):
        service.sign_checklist(
            evidence(),
            {**scope(), "channel": "carrier_pigeon"},
            actor_id=owner.id,
            actor_role="owner",
        )

    row, report = service.sign_checklist(evidence(), scope(), actor_id=owner.id, actor_role="owner")
    db.flush()

    assert row.signed_by == owner.id
    assert row.signed_at == NOW
    assert len(row.items) == len(GO_LIVE_ITEMS)
    assert len(row.digest) == 64
    assert report.ready is False  # operational gates are still missing
    audit = db.execute(
        select(AuditLog).where(AuditLog.action == "pilot.checklist_signed")
    ).scalar_one()
    assert audit.after is not None
    assert audit.after["digest"] == row.digest
    assert audit.after["item_count"] == len(GO_LIVE_ITEMS)
    assert "synthetic-scope-product-doc" not in str(audit.after)

    same, _ = service.sign_checklist(evidence(), scope(), actor_id=owner.id, actor_role="owner")
    db.flush()
    assert same.id == row.id
    assert len(db.execute(select(PilotGoLiveChecklist)).scalars().all()) == 1


def test_full_readiness_and_startup_guard(db: Session, database_url: str) -> None:
    owner = add_user(db, role="owner")
    service = seed_readiness(db, owner)
    db.flush()

    report = service.readiness()
    assert report.ready is True
    assert report.missing == ()
    assert all(item.passed for item in report.items)
    service.assert_live_ready()
    assert_live_ready(lambda: sessionmaker(bind=db.get_bind())(), live_settings(database_url))

    # A stored autonomy policy above A1 blocks live even with a signed checklist.
    policy = db.execute(
        select(AutonomyPolicy).where(AutonomyPolicy.action_type == "quote.send")
    ).scalar_one()
    policy.level = "A2"
    db.flush()
    blocked = service.readiness()
    assert blocked.ready is False
    assert "all_actions_at_a1" in blocked.missing
    assert any(item.startswith("quote.send:A2") for item in blocked.autonomy_violations)
    with pytest.raises(PilotReadinessError):
        service.assert_live_ready()
    with pytest.raises(PilotReadinessError):
        assert_live_ready(lambda: sessionmaker(bind=db.get_bind())(), live_settings(database_url))


def test_live_create_app_refuses_without_checklist_and_starts_when_ready(
    db_factory: sessionmaker[Session], database_url: str
) -> None:
    settings = live_settings(database_url)
    set_key_provider(StaticKeyProvider(b"0123456789abcdef0123456789abcdef"))
    try:
        with pytest.raises(PilotReadinessError), TestClient(create_app(settings)):
            pass

        with db_factory() as db:
            owner = add_user(db, role="owner")
            seed_readiness(db, owner)
            db.commit()

        with TestClient(create_app(settings)) as client:
            assert client.get("/health").json()["mode"] == "live"
    finally:
        set_key_provider(None)


# --------------------------------------------------------------------------
# Staged channel enablement
# --------------------------------------------------------------------------


def test_staged_channel_enablement_enforces_order_and_never_touches_flags(db: Session) -> None:
    owner = add_user(db, role="owner")
    agent = add_user(db, role="agent")
    service = PilotService(db, clock=lambda: NOW)

    with pytest.raises(PilotPermissionError):
        service.record_channel_stage(
            CHANNEL, 1, "enabled", "synthetic-ref", actor_id=agent.id, actor_role="agent"
        )
    with pytest.raises(PilotValidationError):
        service.record_channel_stage(
            "carrier_pigeon", 1, "planned", "synthetic-ref", actor_id=owner.id, actor_role="owner"
        )
    with pytest.raises(PilotValidationError):
        service.record_channel_stage(
            CHANNEL, 1, "enabled", "   ", actor_id=owner.id, actor_role="owner"
        )

    first = service.record_channel_stage(
        CHANNEL,
        1,
        "enabled",
        "synthetic-owner-enabled-email",
        actor_id=owner.id,
        actor_role="owner",
    )
    db.flush()
    assert first.status == "enabled"
    assert db.execute(select(FeatureFlag)).scalars().all() == []

    # Stage 2 cannot be enabled before stage 1 is enabled, and cannot be enabled
    # while stage 1 is only planned.
    with pytest.raises(PilotConflictError):
        service.record_channel_stage(
            "whatsapp", 2, "enabled", "synthetic-ref", actor_id=owner.id, actor_role="owner"
        )

    planned = service.record_channel_stage(
        "whatsapp",
        2,
        "planned",
        "synthetic-next-stage",
        actor_id=owner.id,
        actor_role="owner",
    )
    db.flush()
    assert planned.status == "planned"
    with pytest.raises(PilotConflictError):
        service.record_channel_stage(
            "whatsapp", 2, "enabled", "synthetic-ref", actor_id=owner.id, actor_role="owner"
        )

    # Replaying the same transition is idempotent.
    replay = service.record_channel_stage(
        CHANNEL,
        1,
        "enabled",
        "synthetic-owner-enabled-email",
        actor_id=owner.id,
        actor_role="owner",
    )
    db.flush()
    assert replay.id == first.id
    assert db.execute(select(FeatureFlag)).scalars().all() == []

    db.add(FeatureFlag(key="whatsapp", value={"enabled": True}))
    db.flush()
    enabled_settings = Settings(
        _env_file=None,
        kill_switches={"email": True, "whatsapp": True},
    )
    report = PilotService(db, settings=enabled_settings, clock=lambda: NOW).readiness()
    assert report.ready is False
    assert "no_unstaged_flags" in report.missing


def test_checklist_is_append_only_in_orm_and_database(db: Session) -> None:
    owner = add_user(db, role="owner")
    row, _ = PilotService(db, clock=lambda: NOW).sign_checklist(
        evidence(), scope(), actor_id=owner.id, actor_role="owner"
    )
    db.flush()

    for statement in (
        "UPDATE pilot_go_live_checklists SET digest = 'x' WHERE id = :id",
        "DELETE FROM pilot_go_live_checklists WHERE id = :id",
        "TRUNCATE pilot_go_live_checklists",
    ):
        with pytest.raises(DBAPIError), db.begin_nested():
            if ":id" in statement:
                db.execute(text(statement), {"id": row.id})
            else:
                db.execute(text(statement))

    persisted = db.execute(
        select(PilotGoLiveChecklist).where(PilotGoLiveChecklist.id == row.id)
    ).scalar_one()
    persisted.digest = "tampered"
    with pytest.raises(AppendOnlyError):
        db.flush()


# --------------------------------------------------------------------------
# First-two-weeks monitoring
# --------------------------------------------------------------------------


def test_monitoring_counts_are_deterministic_and_incident_free_is_unmeasured(
    db: Session,
) -> None:
    owner = add_user(db, role="owner")
    service = PilotService(db, clock=lambda: NOW)

    db.add(
        AuditLog(
            actor_type="system",
            action="quote.sent",
            subject_type="quote",
            subject_id=uuid4(),
            at=NOW - timedelta(days=2),
        )
    )
    db.add(
        AuditLog(
            actor_type="system",
            action="quote.sent",
            subject_type="quote",
            subject_id=uuid4(),
            at=NOW - timedelta(days=20),
        )
    )
    db.add(
        AuditLog(
            actor_type="system",
            action="approval.auto_approved",
            subject_type="approval",
            subject_id=uuid4(),
            at=NOW - timedelta(days=1),
            after={"action_type": "booking.confirm"},
        )
    )
    db.add(
        OpsAlert(
            kind="error_rate",
            severity="high",
            status="open",
            reason_codes=["above_threshold"],
            metric_snapshot={"value": 3, "threshold": 1},
        )
    )
    db.flush()

    monitoring = service.monitoring()
    assert monitoring["window_days"] == 14
    assert monitoring["period_start"] == (NOW - timedelta(days=14)).date().isoformat()
    assert monitoring["period_end"] == NOW.date().isoformat()
    assert monitoring["outbound_audit_events"]["quote.sent"] == 1
    assert sum(monitoring["outbound_audit_events"].values()) == 1
    assert monitoring["auto_approved_locked_actions"] == 1
    assert monitoring["open_ops_alerts"] == 1
    assert monitoring["incident_free"] is None
    assert (
        monitoring["incident_free_note"] == "Owner review required; no automatic incident verdict."
    )
    assert monitoring["checklist_ready"] is False
    assert owner.id is not None


# --------------------------------------------------------------------------
# API
# --------------------------------------------------------------------------


@pytest.fixture
def pilot_app(database_url: str, test_settings: Settings) -> FastAPI:
    settings = test_settings.model_copy(
        update={"database_url": database_url, "rate_limit_enabled": False}
    )
    return create_app(settings)


@pytest.fixture
def pilot_client(pilot_app: FastAPI) -> Any:
    with TestClient(pilot_app) as client:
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


def test_pilot_api_status_checklist_channels_and_monitoring(
    pilot_client: TestClient,
    make_user: Any,
    login: Any,
    db_factory: sessionmaker[Session],
) -> None:
    owner, owner_token = login_role(login, pilot_client, make_user, "owner")
    _agent, agent_token = login_role(login, pilot_client, make_user, "agent")
    _admin, admin_token = login_role(login, pilot_client, make_user, "admin")
    _accountant, accountant_token = login_role(login, pilot_client, make_user, "accountant")

    status = pilot_client.get("/pilot/status", headers=bearer(owner_token))
    assert status.status_code == 200, status.text
    assert status.json()["ready"] is False
    assert status.json()["checklist"] is None
    assert status.json()["channels"] == []
    assert len(status.json()["locked_actions"]) == len([s for s in CATALOG.values() if s.locked])

    monitoring = pilot_client.get("/pilot/monitoring", headers=bearer(agent_token))
    assert monitoring.status_code == 200, monitoring.text
    assert monitoring.json()["incident_free"] is None
    assert monitoring.json()["window_days"] == 14

    assert pilot_client.get("/pilot/status", headers=bearer(admin_token)).status_code == 200
    assert pilot_client.get("/pilot/status", headers=bearer(accountant_token)).status_code == 403
    assert (
        pilot_client.get("/pilot/monitoring", headers=bearer(accountant_token)).status_code == 403
    )

    assert (
        pilot_client.post(
            "/pilot/checklist", json={"items": {}, "scope": scope()}, headers=bearer(agent_token)
        ).status_code
        == 403
    )
    assert (
        pilot_client.post(
            "/pilot/channels",
            json={
                "channel": CHANNEL,
                "stage_order": 1,
                "status": "enabled",
                "evidence_ref": "synthetic",
            },
            headers=bearer(admin_token),
        ).status_code
        == 403
    )

    invalid = pilot_client.post(
        "/pilot/checklist", json={"items": {}, "scope": scope()}, headers=bearer(owner_token)
    )
    assert invalid.status_code == 422
    assert invalid.json() == {"error": "pilot_validation_failed"}

    signed = pilot_client.post(
        "/pilot/checklist",
        json={"items": evidence(), "scope": scope()},
        headers=bearer(owner_token),
    )
    assert signed.status_code == 200, signed.text
    assert signed.json()["checklist"]["signed_by"] == str(owner.id)
    assert signed.json()["readiness"]["ready"] is False

    staged = pilot_client.post(
        "/pilot/channels",
        json={
            "channel": CHANNEL,
            "stage_order": 1,
            "status": "enabled",
            "evidence_ref": "synthetic-owner-enabled-email",
        },
        headers=bearer(owner_token),
    )
    assert staged.status_code == 200, staged.text
    assert staged.json()["status"] == "enabled"

    conflict = pilot_client.post(
        "/pilot/channels",
        json={
            "channel": "whatsapp",
            "stage_order": 2,
            "status": "enabled",
            "evidence_ref": "synthetic-ref",
        },
        headers=bearer(owner_token),
    )
    assert conflict.status_code == 409
    assert conflict.json() == {"error": "pilot_conflict"}

    with db_factory() as db:
        actions = {row.action for row in db.execute(select(AuditLog)).scalars().all()}
    assert {"pilot.checklist_signed", "pilot.channel_stage_recorded"} <= actions
