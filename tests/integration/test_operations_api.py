"""Read-only bookings list API for the operations dashboard."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from travelos.api.app import create_app
from travelos.booking.models import Booking
from travelos.core.config import Settings
from travelos.security.totp import generate_code

pytestmark = pytest.mark.integration


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def login_role(login: Any, client: TestClient, make_user: Any, role: str) -> str:
    user = make_user(
        email=f"{role}-{uuid4().hex[:8]}@example.test",
        role=role,
        mfa_enrolled=role in {"owner", "admin"},
    )
    code = generate_code(user.mfa_secret) if user.mfa_secret else None
    response = login(client, user, code=code)
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


@pytest.fixture
def operations_app(database_url: str, test_settings: Settings) -> FastAPI:
    return create_app(
        test_settings.model_copy(update={"database_url": database_url, "rate_limit_enabled": False})
    )


@pytest.fixture
def operations_client(operations_app: FastAPI) -> Any:
    with TestClient(operations_app) as client:
        yield client


def test_bookings_list_is_empty_read_only_and_role_gated(
    operations_client: TestClient, make_user: Any, login: Any, db_factory: sessionmaker[Session]
) -> None:
    owner_token = login_role(login, operations_client, make_user, "owner")
    agent_token = login_role(login, operations_client, make_user, "agent")
    admin_token = login_role(login, operations_client, make_user, "admin")
    accountant_token = login_role(login, operations_client, make_user, "accountant")

    assert operations_client.get("/bookings", headers=bearer(owner_token)).json() == []
    assert operations_client.get("/bookings", headers=bearer(agent_token)).status_code == 200
    assert operations_client.get("/bookings", headers=bearer(admin_token)).status_code == 200
    denied = operations_client.get("/bookings", headers=bearer(accountant_token))
    assert denied.status_code == 403
    assert denied.json() == {"error": "permission_denied"}

    with db_factory() as db:
        from travelos.quotes.records import QuoteRecord

        quote = QuoteRecord(expires_at=datetime(2027, 1, 1, 9, 0, tzinfo=UTC))
        db.add(quote)
        db.flush()
        db.add(
            Booking(
                quote_id=quote.id,
                revision_number=1,
                state="PENDING_CONFIRMATION",
                supplier="MockAir",
                offer_id="synthetic-offer-1",
                traveller_count=2,
                total_paise=1_084_000,
                currency="INR",
                created_at=datetime(2026, 12, 20, 9, 0, tzinfo=UTC),
            )
        )
        db.commit()

    listed = operations_client.get("/bookings", headers=bearer(owner_token))
    assert listed.status_code == 200
    rows = listed.json()
    assert len(rows) == 1
    assert rows[0]["supplier"] == "MockAir"
    assert rows[0]["total_paise"] == 1_084_000
    assert rows[0]["currency"] == "INR"
    assert rows[0]["state"] == "PENDING_CONFIRMATION"
    assert rows[0]["ticket_ref"] is None

    with db_factory() as db:
        assert len(db.execute(select(Booking)).scalars().all()) == 1
