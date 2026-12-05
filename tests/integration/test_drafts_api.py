"""Integration tests for the draft read/edit API and conversation filter (017d1).

All customers, messages, drafts and identities here are synthetic. No endpoint
in this module sends anything; edits only change stored draft text and write an
audit row without the text.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from travelos.approval.models import ApprovalRequest
from travelos.channels.models import Conversation, Message
from travelos.core.db import DEFAULT_TENANT_ID
from travelos.core.models import AuditLog
from travelos.inquiry.models import Inquiry, MessageDraft
from travelos.security.totp import generate_code

MFA_ROLES = {"owner", "admin"}
NOW = datetime(2026, 12, 5, 9, 0, tzinfo=UTC)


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


def seed_draft(
    db_factory: sessionmaker[Session],
    *,
    tenant_id: UUID = DEFAULT_TENANT_ID,
    status: str = "draft",
    kind: str = "clarification",
    approval_id: UUID | None = None,
    with_approval: bool = False,
    body: str = "Please share your travel dates.",
    minutes_ago: int = 0,
    inquiry_id: UUID | None = None,
) -> UUID:
    with db_factory() as db:
        if inquiry_id is None:
            inquiry = Inquiry(trip_type="package")
            db.add(inquiry)
            db.flush()
            inquiry_id = inquiry.id
        if with_approval:
            approval = ApprovalRequest(
                tenant_id=tenant_id,
                action_type="message.clarifying_questions",
                subject_type="inquiry",
                subject_id=inquiry_id,
                status="pending",
                level="A1",
                proposed={"inquiry_id": str(inquiry_id)},
                requires_four_eyes=False,
                approvals_needed=1,
                approvals_count=0,
            )
            db.add(approval)
            db.flush()
            approval_id = approval.id
        row = MessageDraft(
            tenant_id=tenant_id,
            inquiry_id=inquiry_id,
            channel="whatsapp",
            kind=kind,
            status=status,
            approval_id=approval_id,
            body=body,
            sent_at=NOW if status == "sent" else None,
            created_at=NOW - timedelta(minutes=minutes_ago),
        )
        db.add(row)
        db.commit()
        return row.id


def test_agent_lists_drafts_newest_first_and_filters(
    auth_client: TestClient,
    make_user,
    login,
    db_factory: sessionmaker[Session],
) -> None:
    old = seed_draft(db_factory, minutes_ago=10, body="Older draft")
    new = seed_draft(db_factory, body="Newer draft", kind="acknowledgement")
    decided = seed_draft(db_factory, status="approved", minutes_ago=5)
    token, _ = login_as(login, auth_client, make_user, "agent")

    response = auth_client.get("/drafts", headers=bearer(token))
    assert response.status_code == 200, response.text
    assert [row["id"] for row in response.json()] == [str(new), str(decided), str(old)]
    assert response.json()[0]["editable"] is True
    assert response.json()[1]["editable"] is False

    filtered = auth_client.get("/drafts", params={"status": "approved"}, headers=bearer(token))
    assert [row["id"] for row in filtered.json()] == [str(decided)]

    typed = auth_client.get("/drafts", params={"kind": "acknowledgement"}, headers=bearer(token))
    assert [row["id"] for row in typed.json()] == [str(new)]

    limited = auth_client.get("/drafts", params={"limit": 1}, headers=bearer(token))
    assert len(limited.json()) == 1

    assert (
        auth_client.get("/drafts", params={"status": "waiting"}, headers=bearer(token)).status_code
        == 422
    )
    assert (
        auth_client.get("/drafts", params={"limit": 500}, headers=bearer(token)).status_code == 422
    )


def test_other_tenants_drafts_are_not_visible(
    auth_client: TestClient,
    make_user,
    login,
    db_factory: sessionmaker[Session],
) -> None:
    seed_draft(db_factory, tenant_id=uuid4())
    token, _ = login_as(login, auth_client, make_user, "agent")

    assert auth_client.get("/drafts", headers=bearer(token)).json() == []


def test_agent_can_edit_a_plain_draft_without_logging_its_text(
    auth_client: TestClient,
    make_user,
    login,
    db_factory: sessionmaker[Session],
    audit_rows: Callable[..., list[AuditLog]],
) -> None:
    draft_id = seed_draft(db_factory, body="Old body")
    token, user_id = login_as(login, auth_client, make_user, "agent")

    response = auth_client.patch(
        f"/drafts/{draft_id}",
        json={"body": "  A revised body\nwith a second line  "},
        headers=bearer(token),
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["body"] == "A revised body\nwith a second line"
    assert body["editable"] is True

    with db_factory() as db:
        stored = db.get(MessageDraft, draft_id)
        assert stored is not None
        assert stored.body == "A revised body\nwith a second line"

    rows = audit_rows("inquiry.draft.edited")
    assert len(rows) == 1
    assert rows[0].actor_id == user_id
    assert rows[0].after is not None
    assert rows[0].after["chars_before"] == len("Old body")
    assert rows[0].after["chars_after"] == len("A revised body\nwith a second line")
    assert "revised body" not in str(rows[0].after).lower()


@pytest.mark.parametrize(
    ("status", "approval_linked"),
    [("approved", False), ("rejected", False), ("sent", False), ("draft", True)],
)
def test_decided_sent_and_approval_linked_drafts_are_read_only(
    auth_client: TestClient,
    make_user,
    login,
    db_factory: sessionmaker[Session],
    status: str,
    approval_linked: bool,
) -> None:
    draft_id = seed_draft(db_factory, status=status, with_approval=approval_linked)
    token, _ = login_as(login, auth_client, make_user, "agent")

    response = auth_client.patch(
        f"/drafts/{draft_id}", json={"body": "New body"}, headers=bearer(token)
    )

    assert response.status_code == 409
    assert response.json()["error"] == "draft_not_editable"


def test_unchanged_and_invalid_bodies_are_refused(
    auth_client: TestClient,
    make_user,
    login,
    db_factory: sessionmaker[Session],
) -> None:
    draft_id = seed_draft(db_factory, body="Original body")
    token, _ = login_as(login, auth_client, make_user, "agent")

    unchanged = auth_client.patch(
        f"/drafts/{draft_id}", json={"body": "  Original body  "}, headers=bearer(token)
    )
    assert unchanged.status_code == 422
    assert unchanged.json()["error"] == "draft_unchanged"

    invalid = auth_client.patch(
        f"/drafts/{draft_id}", json={"body": "bad\x00body"}, headers=bearer(token)
    )
    assert invalid.status_code == 422
    assert invalid.json()["error"] == "invalid_draft_body"


@pytest.mark.parametrize("role", ["accountant", "admin"])
def test_roles_without_crm_write_cannot_edit(
    auth_client: TestClient,
    make_user,
    login,
    db_factory: sessionmaker[Session],
    role: str,
) -> None:
    draft_id = seed_draft(db_factory)
    token, _ = login_as(login, auth_client, make_user, role)

    response = auth_client.patch(
        f"/drafts/{draft_id}", json={"body": "New body"}, headers=bearer(token)
    )

    assert response.status_code == 403
    assert response.json()["error"] == "permission_denied"


def test_other_tenants_draft_cannot_be_edited(
    auth_client: TestClient,
    make_user,
    login,
    db_factory: sessionmaker[Session],
) -> None:
    draft_id = seed_draft(db_factory, tenant_id=uuid4())
    token, _ = login_as(login, auth_client, make_user, "agent")

    response = auth_client.patch(
        f"/drafts/{draft_id}", json={"body": "New body"}, headers=bearer(token)
    )

    assert response.status_code == 404
    assert response.json()["error"] == "draft_not_found"


def test_timeline_can_be_filtered_to_one_conversation(
    auth_client: TestClient,
    make_user,
    login,
    db_factory: sessionmaker[Session],
) -> None:
    with db_factory() as db:
        first = Conversation(
            tenant_id=DEFAULT_TENANT_ID, channel="whatsapp", external_thread_id=uuid4().hex
        )
        second = Conversation(
            tenant_id=DEFAULT_TENANT_ID, channel="email", external_thread_id=uuid4().hex
        )
        db.add_all([first, second])
        db.flush()
        for conversation, channel, body in (
            (first, "whatsapp", "First thread"),
            (second, "email", "Second thread"),
        ):
            db.add(
                Message(
                    tenant_id=DEFAULT_TENANT_ID,
                    conversation_id=conversation.id,
                    direction="inbound",
                    channel=channel,
                    body=body,
                    external_id=uuid4().hex,
                    occurred_at=NOW,
                )
            )
        db.commit()
        first_id = first.id

    token, _ = login_as(login, auth_client, make_user, "agent")

    response = auth_client.get(
        "/crm/timeline", params={"conversation_id": str(first_id)}, headers=bearer(token)
    )

    assert response.status_code == 200, response.text
    assert [row["body"] for row in response.json()] == ["First thread"]
