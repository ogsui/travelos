"""Integration tests for the read-only human task queue (task 017b)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from travelos.core.db import DEFAULT_TENANT_ID
from travelos.core.models import HumanTask
from travelos.security.totp import generate_code

MFA_ROLES = {"owner", "admin"}


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def login_as(login, client: TestClient, make_user, role: str) -> tuple[str, UUID]:
    user = make_user(
        email=f"{role}-{uuid4().hex[:8]}@example.test",
        role=role,
        mfa_enrolled=role in MFA_ROLES,
    )
    code = generate_code(user.mfa_secret) if user.mfa_secret else None
    response = login(client, user, code=code)
    assert response.status_code == 200, response.text
    return response.json()["access_token"], user.id


def seed_task(
    db_factory: sessionmaker[Session],
    *,
    title: str,
    task_type: str = "conversation.handoff",
    assignee_role: str | None = "agent",
    assignee_user_id: UUID | None = None,
    priority: str = "normal",
    status: str = "open",
    due_at: datetime | None = None,
    tenant_id: UUID = DEFAULT_TENANT_ID,
) -> UUID:
    with db_factory() as db:
        task = HumanTask(
            tenant_id=tenant_id,
            task_type=task_type,
            subject_type="inquiry",
            subject_id=uuid4(),
            title=title,
            assignee_role=assignee_role,
            assignee_user_id=assignee_user_id,
            priority=priority,
            status=status,
            due_at=due_at,
        )
        db.add(task)
        db.commit()
        return task.id


def titles(response) -> list[str]:
    assert response.status_code == 200, response.text
    return [row["title"] for row in response.json()]


def test_owner_sees_every_task_in_priority_and_due_order(
    auth_client: TestClient,
    make_user,
    login,
    db_factory: sessionmaker[Session],
) -> None:
    now = datetime.now(UTC)
    seed_task(db_factory, title="low", priority="low")
    seed_task(db_factory, title="normal-later", priority="normal", due_at=now + timedelta(days=2))
    seed_task(db_factory, title="normal-sooner", priority="normal", due_at=now + timedelta(days=1))
    seed_task(db_factory, title="normal-undated", priority="normal")
    seed_task(db_factory, title="high", priority="high", assignee_role="admin")
    seed_task(db_factory, title="urgent", priority="urgent", assignee_role="owner")

    token, _ = login_as(login, auth_client, make_user, "owner")

    assert titles(auth_client.get("/human-tasks", headers=bearer(token))) == [
        "urgent",
        "high",
        "normal-sooner",
        "normal-later",
        "normal-undated",
        "low",
    ]


def test_agent_sees_role_and_personal_tasks_only(
    auth_client: TestClient,
    make_user,
    login,
    db_factory: sessionmaker[Session],
) -> None:
    token, agent_id = login_as(login, auth_client, make_user, "agent")
    seed_task(db_factory, title="role-task", assignee_role="agent")
    seed_task(db_factory, title="personal-task", assignee_role=None, assignee_user_id=agent_id)
    seed_task(db_factory, title="owner-task", assignee_role="owner")
    seed_task(db_factory, title="admin-task", assignee_role="admin")
    seed_task(db_factory, title="unassigned-task", assignee_role=None)

    assert sorted(titles(auth_client.get("/human-tasks", headers=bearer(token)))) == [
        "personal-task",
        "role-task",
    ]


def test_owner_pricing_decision_is_not_visible_to_an_agent(
    auth_client: TestClient,
    make_user,
    login,
    db_factory: sessionmaker[Session],
) -> None:
    seed_task(
        db_factory,
        title="Owner decision needed on price",
        task_type="pricing.owner_decision",
        assignee_role="owner",
        priority="high",
    )
    token, _ = login_as(login, auth_client, make_user, "agent")

    assert titles(auth_client.get("/human-tasks", headers=bearer(token))) == []


def test_admin_sees_admin_tasks_not_owner_tasks(
    auth_client: TestClient,
    make_user,
    login,
    db_factory: sessionmaker[Session],
) -> None:
    seed_task(
        db_factory, title="dead-letter", task_type="outbox.dead_letter", assignee_role="admin"
    )
    seed_task(db_factory, title="owner-task", assignee_role="owner")
    token, _ = login_as(login, auth_client, make_user, "admin")

    assert titles(auth_client.get("/human-tasks", headers=bearer(token))) == ["dead-letter"]


def test_filters_by_status_and_task_type(
    auth_client: TestClient,
    make_user,
    login,
    db_factory: sessionmaker[Session],
) -> None:
    seed_task(db_factory, title="open-handoff")
    seed_task(db_factory, title="done-handoff", status="done")
    seed_task(db_factory, title="open-dead-letter", task_type="outbox.dead_letter")
    token, _ = login_as(login, auth_client, make_user, "owner")

    open_only = auth_client.get("/human-tasks", params={"status": "open"}, headers=bearer(token))
    assert sorted(titles(open_only)) == ["open-dead-letter", "open-handoff"]

    typed = auth_client.get(
        "/human-tasks", params={"task_type": "outbox.dead_letter"}, headers=bearer(token)
    )
    assert titles(typed) == ["open-dead-letter"]

    done = auth_client.get("/human-tasks", params={"status": "done"}, headers=bearer(token))
    assert titles(done) == ["done-handoff"]


def test_limit_applies_and_out_of_range_limits_are_rejected(
    auth_client: TestClient,
    make_user,
    login,
    db_factory: sessionmaker[Session],
) -> None:
    for index in range(3):
        seed_task(db_factory, title=f"task-{index}", priority="urgent")
    token, _ = login_as(login, auth_client, make_user, "owner")

    limited = auth_client.get("/human-tasks", params={"limit": 2}, headers=bearer(token))
    assert len(titles(limited)) == 2

    assert (
        auth_client.get("/human-tasks", params={"limit": 0}, headers=bearer(token)).status_code
        == 422
    )
    assert (
        auth_client.get("/human-tasks", params={"limit": 500}, headers=bearer(token)).status_code
        == 422
    )


def test_an_unknown_status_is_rejected_not_silently_empty(
    auth_client: TestClient, make_user, login
) -> None:
    token, _ = login_as(login, auth_client, make_user, "owner")

    response = auth_client.get("/human-tasks", params={"status": "waiting"}, headers=bearer(token))

    assert response.status_code == 422


def test_other_tenants_tasks_are_not_visible(
    auth_client: TestClient,
    make_user,
    login,
    db_factory: sessionmaker[Session],
) -> None:
    seed_task(db_factory, title="our-task")
    seed_task(db_factory, title="their-task", tenant_id=uuid4())
    token, _ = login_as(login, auth_client, make_user, "owner")

    assert titles(auth_client.get("/human-tasks", headers=bearer(token))) == ["our-task"]


@pytest.mark.parametrize("role", ["owner", "agent", "admin"])
def test_task_read_allows_operators(auth_client: TestClient, make_user, login, role: str) -> None:
    token, _ = login_as(login, auth_client, make_user, role)

    assert auth_client.get("/human-tasks", headers=bearer(token)).status_code == 200


def test_task_read_denies_accountant(
    auth_client: TestClient, make_user, login, audit_rows: Callable[..., list]
) -> None:
    token, _ = login_as(login, auth_client, make_user, "accountant")

    response = auth_client.get("/human-tasks", headers=bearer(token))

    assert response.status_code == 403
    assert response.json()["error"] == "permission_denied"
    assert audit_rows("auth.permission_denied")
