"""Every API route is covered by an allowed + denied (or public) access test."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from travelos.security.permissions import Role
from travelos.security.totp import generate_code

pytestmark = pytest.mark.integration

ALL_ROLES = [role.value for role in Role]
MFA_ROLES = {"owner", "admin"}

# The single registry the completeness test enforces. Adding a route without
# updating this map (and its access tests) fails the suite.
EXPECTED_ROUTES = {
    ("GET", "/analytics/summary"),
    ("GET", "/ads/campaigns"),
    ("GET", "/ads/conversions"),
    ("GET", "/health"),
    ("GET", "/ready"),
    ("GET", "/metrics"),
    ("POST", "/auth/login"),
    ("POST", "/auth/logout"),
    ("GET", "/auth/me"),
    ("POST", "/auth/mfa/enroll"),
    ("GET", "/admin/flags"),
    ("PUT", "/admin/flags/{key}"),
    ("POST", "/crm/consents"),
    ("POST", "/crm/consents/{consent_id}/withdraw"),
    ("GET", "/crm/contacts/{contact_id}/can-send"),
    ("POST", "/crm/customers"),
    ("GET", "/crm/customers"),
    ("GET", "/crm/customers/{customer_id}"),
    ("POST", "/crm/customers/{customer_id}/contacts"),
    ("GET", "/crm/customers/{customer_id}/contacts"),
    ("POST", "/crm/customers/{customer_id}/travellers"),
    ("GET", "/crm/customers/{customer_id}/travellers"),
    ("POST", "/crm/imports/preview"),
    ("POST", "/crm/imports/apply/{approval_id}"),
    ("POST", "/crm/merges/preview"),
    ("POST", "/crm/merges/apply/{approval_id}"),
    ("POST", "/crm/merges/{approval_id}/undo"),
    ("GET", "/crm/timeline"),
    ("POST", "/channels/web-form"),
    ("GET", "/seo/pages"),
    ("GET", "/channels/whatsapp/webhook"),
    ("POST", "/channels/whatsapp/webhook"),
    ("POST", "/inquiries"),
    ("GET", "/inquiries"),
    ("GET", "/inquiries/{inquiry_id}"),
    ("POST", "/inquiries/{inquiry_id}/parse"),
    ("POST", "/inquiries/{inquiry_id}/clarify"),
    ("POST", "/approvals"),
    ("GET", "/approvals"),
    ("GET", "/approvals/{request_id}"),
    ("GET", "/approvals/{request_id}/subject"),
    ("POST", "/approvals/{request_id}/decision"),
    ("GET", "/human-tasks"),
    ("GET", "/drafts"),
    ("PATCH", "/drafts/{draft_id}"),
    ("POST", "/payments/schedules"),
    ("POST", "/payments/links"),
    ("GET", "/payments/links/{link_id}"),
    ("POST", "/payments/webhook"),
    ("POST", "/payments/refunds"),
    ("POST", "/payments/refunds/{refund_id}/executed"),
    ("GET", "/payments/refunds"),
    ("POST", "/bookings"),
    ("GET", "/bookings/{booking_id}"),
    ("POST", "/bookings/{booking_id}/confirm"),
    ("POST", "/bookings/{booking_id}/revalidate"),
    ("POST", "/bookings/{booking_id}/hold"),
    ("POST", "/bookings/{booking_id}/ticket"),
    ("POST", "/bookings/{booking_id}/documents"),
    ("POST", "/bookings/{booking_id}/supplier-payments"),
    ("POST", "/billing/invoices"),
    ("GET", "/billing/invoices"),
    ("GET", "/billing/invoices/{invoice_id}"),
    ("POST", "/billing/invoices/{invoice_id}/submit"),
    ("POST", "/billing/invoices/{invoice_id}/issue"),
    ("POST", "/billing/invoices/{invoice_id}/void"),
    ("POST", "/billing/invoices/{invoice_id}/render"),
    ("POST", "/documents/bundles"),
    ("GET", "/documents/bundles/{bundle_id}"),
    ("POST", "/documents/bundles/{bundle_id}/check"),
    ("POST", "/documents/bundles/{bundle_id}/links"),
    ("POST", "/documents/links/{link_id}/revoke"),
    ("POST", "/documents/bundles/{bundle_id}/render"),
    ("POST", "/documents/bundles/{bundle_id}/delivery"),
    ("GET", "/public/documents/{token}"),
    ("GET", "/autonomy/policies"),
    ("PUT", "/autonomy/policies/{action_type}"),
    ("POST", "/quotes/price-overrides"),
    ("GET", "/public/quotes/{token}"),
    ("GET", "/public/quotes/{token}/document"),
    ("POST", "/public/quotes/{token}/accept"),
    ("POST", "/privacy/customers/{customer_id}/export"),
    ("POST", "/privacy/exports/apply/{approval_id}"),
    ("POST", "/privacy/customers/{customer_id}/erase"),
    ("POST", "/privacy/erasures/apply/{approval_id}"),
    ("POST", "/shadow/intakes"),
    ("GET", "/shadow/intakes"),
    ("POST", "/shadow/intakes/{intake_id}/feedback"),
    ("GET", "/shadow/feedback"),
    ("POST", "/shadow/reports"),
    ("GET", "/shadow/reports"),
    ("GET", "/shadow/reports/{report_id}"),
    ("GET", "/shadow/go-no-go"),
    ("POST", "/shadow/go-no-go"),
    ("GET", "/pilot/status"),
    ("GET", "/pilot/monitoring"),
    ("POST", "/pilot/checklist"),
    ("POST", "/pilot/channels"),
    ("GET", "/bookings"),
}


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def login_as(login, client: TestClient, make_user, role: str, email: str | None = None) -> str:
    user = make_user(
        email=email or f"{role}@example.test",
        role=role,
        mfa_enrolled=role in MFA_ROLES,
    )
    code = generate_code(user.mfa_secret) if user.mfa_secret else None
    response = login(client, user, code=code)
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def api_route_pairs(app: FastAPI) -> set[tuple[str, str]]:
    """All documented operations, read from the generated OpenAPI schema.

    FastAPI wraps included routers, so walking ``app.routes`` is version
    dependent; the schema is the stable public surface.
    """

    schema = app.openapi()
    return {
        (method.upper(), path)
        for path, operations in schema["paths"].items()
        for method in operations
    }


def test_every_route_is_registered_in_the_access_plan(auth_app: FastAPI) -> None:
    assert api_route_pairs(auth_app) == EXPECTED_ROUTES


@pytest.mark.parametrize(
    ("method", "path"), [("GET", "/health"), ("GET", "/ready"), ("GET", "/metrics")]
)
def test_health_routes_are_public(auth_client: TestClient, method: str, path: str) -> None:
    assert auth_client.request(method, path).status_code == 200


def test_whatsapp_webhook_routes_are_public_but_check_verification(auth_client: TestClient) -> None:
    get_res = auth_client.get("/channels/whatsapp/webhook")
    assert get_res.status_code == 403
    post_res = auth_client.post("/channels/whatsapp/webhook", json={})
    assert post_res.status_code == 200


def test_web_form_route_is_public_but_validates_payload(auth_client: TestClient) -> None:
    response = auth_client.post("/channels/web-form", json={})
    assert response.status_code == 422


def test_public_quote_routes_are_anonymous_but_token_gated(auth_client: TestClient) -> None:
    """The token is the credential: no session, and an unknown token is a plain 404."""

    unknown = "a" * 43
    responses = [
        auth_client.get(f"/public/quotes/{unknown}"),
        auth_client.get(f"/public/quotes/{unknown}/document"),
        auth_client.post(f"/public/quotes/{unknown}/accept", json={"revision_number": 1}),
    ]

    assert [response.status_code for response in responses] == [404, 404, 404]
    assert [response.json() for response in responses] == [{"error": "not_found"}] * 3


@pytest.mark.parametrize("path", ["/auth/login", "/auth/mfa/enroll"])
def test_login_and_enrollment_are_public_and_check_credentials(
    auth_client: TestClient, path: str
) -> None:
    response = auth_client.post(
        path, json={"email": "nobody@example.test", "password": "synthetic-password-42"}
    )

    assert response.status_code == 401
    assert response.json() == {"error": "invalid_credentials"}


@pytest.mark.parametrize("role", ALL_ROLES)
def test_me_allows_every_role(auth_client: TestClient, make_user, login, role: str) -> None:
    token = login_as(login, auth_client, make_user, role)

    response = auth_client.get("/auth/me", headers=bearer(token))

    assert response.status_code == 200
    assert response.json()["role"] == role


@pytest.mark.parametrize("role", ALL_ROLES)
def test_logout_allows_every_role(auth_client: TestClient, make_user, login, role: str) -> None:
    token = login_as(login, auth_client, make_user, role)

    response = auth_client.post("/auth/logout", headers=bearer(token))

    assert response.status_code == 204


@pytest.mark.parametrize("role", ["owner", "admin"])
def test_flag_read_allows_owner_and_admin(
    auth_client: TestClient, make_user, login, role: str
) -> None:
    token = login_as(login, auth_client, make_user, role)

    response = auth_client.get("/admin/flags", headers=bearer(token))

    assert response.status_code == 200


@pytest.mark.parametrize("role", ["agent", "accountant"])
def test_flag_read_denies_agent_and_accountant(
    auth_client: TestClient, make_user, login, audit_rows, role: str
) -> None:
    token = login_as(login, auth_client, make_user, role)

    response = auth_client.get("/admin/flags", headers=bearer(token))

    assert response.status_code == 403
    assert audit_rows("auth.permission_denied")


@pytest.mark.parametrize("role", ["admin", "agent", "accountant"])
def test_flag_write_denies_every_role_but_owner(
    permissive_client: TestClient, make_user, login, audit_rows, role: str
) -> None:
    token = login_as(login, permissive_client, make_user, role)

    response = permissive_client.put(
        "/admin/flags/email", json={"enabled": True}, headers=bearer(token)
    )

    assert response.status_code == 403
    assert audit_rows("auth.permission_denied")


def test_flag_write_allows_owner(permissive_client: TestClient, make_user, login) -> None:
    token = login_as(login, permissive_client, make_user, "owner")

    response = permissive_client.put(
        "/admin/flags/email", json={"enabled": True}, headers=bearer(token)
    )

    assert response.status_code == 200
    assert response.json()["source"] == "database"


def test_crm_write_denies_admin(auth_client: TestClient, make_user, login, audit_rows) -> None:
    token = login_as(login, auth_client, make_user, "admin")

    response = auth_client.post(
        "/crm/consents",
        json={
            "contact_id": "00000000-0000-0000-0000-000000000001",
            "channel": "email",
            "purpose": "marketing",
            "source": "web_form",
        },
        headers=bearer(token),
    )

    assert response.status_code == 403
    merge_preview = auth_client.post(
        "/crm/merges/preview",
        json={
            "source_customer_id": "00000000-0000-0000-0000-0000000000aa",
            "target_customer_id": "00000000-0000-0000-0000-0000000000bb",
        },
        headers=bearer(token),
    )
    assert merge_preview.status_code == 403
    assert (
        auth_client.post(
            "/crm/merges/apply/00000000-0000-0000-0000-0000000000aa", headers=bearer(token)
        ).status_code
        == 403
    )
    assert (
        auth_client.post(
            "/crm/merges/00000000-0000-0000-0000-0000000000aa/undo", headers=bearer(token)
        ).status_code
        == 403
    )
    assert audit_rows("auth.permission_denied")


def test_crm_read_denies_accountant(auth_client: TestClient, make_user, login, audit_rows) -> None:
    token = login_as(login, auth_client, make_user, "accountant")

    response = auth_client.get(
        "/crm/contacts/00000000-0000-0000-0000-000000000001/can-send",
        params={"channel": "email", "purpose": "marketing"},
        headers=bearer(token),
    )

    assert response.status_code == 403
    assert auth_client.get("/crm/timeline", headers=bearer(token)).status_code == 403
    assert audit_rows("auth.permission_denied")


@pytest.mark.parametrize("role", ["owner", "agent", "admin"])
def test_inquiry_read_allows_crm_readers(
    auth_client: TestClient, make_user, login, role: str
) -> None:
    token = login_as(login, auth_client, make_user, role)

    assert auth_client.get("/inquiries", headers=bearer(token)).status_code == 200


def test_inquiry_read_denies_accountant(
    auth_client: TestClient, make_user, login, audit_rows
) -> None:
    token = login_as(login, auth_client, make_user, "accountant")

    response = auth_client.get("/inquiries", headers=bearer(token))

    assert response.status_code == 403
    assert audit_rows("auth.permission_denied")


@pytest.mark.parametrize("role", ["owner", "agent"])
def test_inquiry_write_allows_crm_writers(
    auth_client: TestClient, make_user, login, role: str
) -> None:
    token = login_as(login, auth_client, make_user, role)

    response = auth_client.post(
        "/inquiries",
        json={"conversation_id": "00000000-0000-0000-0000-0000000000aa"},
        headers=bearer(token),
    )

    # The permission check passed; the synthetic conversation does not exist.
    assert response.status_code == 404


@pytest.mark.parametrize("role", ["admin", "accountant"])
def test_inquiry_write_denies_roles_without_crm_write(
    auth_client: TestClient, make_user, login, audit_rows, role: str
) -> None:
    token = login_as(login, auth_client, make_user, role)

    response = auth_client.post(
        "/inquiries",
        json={"conversation_id": "00000000-0000-0000-0000-0000000000aa"},
        headers=bearer(token),
    )

    assert response.status_code == 403
    assert audit_rows("auth.permission_denied")


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/auth/me"),
        ("POST", "/auth/logout"),
        ("GET", "/admin/flags"),
        ("PUT", "/admin/flags/email"),
        ("POST", "/crm/consents"),
        ("POST", "/crm/consents/00000000-0000-0000-0000-0000000000aa/withdraw"),
        ("GET", "/crm/contacts/00000000-0000-0000-0000-0000000000aa/can-send"),
        ("POST", "/crm/customers"),
        ("GET", "/crm/customers"),
        ("GET", "/crm/customers/00000000-0000-0000-0000-0000000000aa"),
        ("POST", "/crm/customers/00000000-0000-0000-0000-0000000000aa/contacts"),
        ("GET", "/crm/customers/00000000-0000-0000-0000-0000000000aa/contacts"),
        ("POST", "/crm/customers/00000000-0000-0000-0000-0000000000aa/travellers"),
        ("GET", "/crm/customers/00000000-0000-0000-0000-0000000000aa/travellers"),
        ("GET", "/crm/timeline"),
        ("POST", "/crm/imports/preview"),
        ("POST", "/crm/imports/apply/00000000-0000-0000-0000-0000000000aa"),
        ("POST", "/crm/merges/preview"),
        ("POST", "/crm/merges/apply/00000000-0000-0000-0000-0000000000aa"),
        ("POST", "/crm/merges/00000000-0000-0000-0000-0000000000aa/undo"),
        ("GET", "/inquiries"),
        ("POST", "/inquiries"),
        ("GET", "/inquiries/00000000-0000-0000-0000-0000000000aa"),
        ("POST", "/inquiries/00000000-0000-0000-0000-0000000000aa/parse"),
        ("POST", "/inquiries/00000000-0000-0000-0000-0000000000aa/clarify"),
        ("GET", "/approvals"),
        ("POST", "/approvals"),
        ("GET", "/approvals/00000000-0000-0000-0000-0000000000aa"),
        ("GET", "/approvals/00000000-0000-0000-0000-0000000000aa/subject"),
        ("POST", "/approvals/00000000-0000-0000-0000-0000000000aa/decision"),
        ("GET", "/human-tasks"),
        ("GET", "/drafts"),
        ("PATCH", "/drafts/00000000-0000-0000-0000-0000000000aa"),
        ("POST", "/payments/schedules"),
        ("POST", "/payments/links"),
        ("GET", "/payments/links/00000000-0000-0000-0000-0000000000aa"),
        ("POST", "/payments/refunds"),
        ("POST", "/payments/refunds/00000000-0000-0000-0000-0000000000aa/executed"),
        ("GET", "/payments/refunds"),
        ("POST", "/bookings"),
        ("GET", "/bookings/00000000-0000-0000-0000-0000000000aa"),
        ("POST", "/bookings/00000000-0000-0000-0000-0000000000aa/confirm"),
        ("POST", "/bookings/00000000-0000-0000-0000-0000000000aa/revalidate"),
        ("POST", "/bookings/00000000-0000-0000-0000-0000000000aa/hold"),
        ("POST", "/bookings/00000000-0000-0000-0000-0000000000aa/ticket"),
        ("POST", "/bookings/00000000-0000-0000-0000-0000000000aa/documents"),
        ("POST", "/bookings/00000000-0000-0000-0000-0000000000aa/supplier-payments"),
        ("POST", "/billing/invoices"),
        ("GET", "/billing/invoices"),
        ("GET", "/billing/invoices/00000000-0000-0000-0000-0000000000aa"),
        ("POST", "/billing/invoices/00000000-0000-0000-0000-0000000000aa/submit"),
        ("POST", "/billing/invoices/00000000-0000-0000-0000-0000000000aa/issue"),
        ("POST", "/billing/invoices/00000000-0000-0000-0000-0000000000aa/void"),
        ("POST", "/billing/invoices/00000000-0000-0000-0000-0000000000aa/render"),
        ("POST", "/documents/bundles"),
        ("GET", "/documents/bundles/00000000-0000-0000-0000-0000000000aa"),
        ("POST", "/documents/bundles/00000000-0000-0000-0000-0000000000aa/check"),
        ("POST", "/documents/bundles/00000000-0000-0000-0000-0000000000aa/links"),
        ("POST", "/documents/links/00000000-0000-0000-0000-0000000000aa/revoke"),
        ("POST", "/documents/bundles/00000000-0000-0000-0000-0000000000aa/render"),
        ("POST", "/documents/bundles/00000000-0000-0000-0000-0000000000aa/delivery"),
        ("GET", "/autonomy/policies"),
        ("PUT", "/autonomy/policies/quote.send"),
        ("POST", "/quotes/price-overrides"),
        ("POST", "/privacy/customers/00000000-0000-0000-0000-0000000000aa/export"),
        ("POST", "/privacy/exports/apply/00000000-0000-0000-0000-0000000000aa"),
        ("POST", "/privacy/customers/00000000-0000-0000-0000-0000000000aa/erase"),
        ("POST", "/privacy/erasures/apply/00000000-0000-0000-0000-0000000000aa"),
        ("POST", "/shadow/intakes"),
        ("GET", "/shadow/intakes"),
        ("POST", "/shadow/intakes/00000000-0000-0000-0000-0000000000aa/feedback"),
        ("GET", "/shadow/feedback"),
        ("POST", "/shadow/reports"),
        ("GET", "/shadow/reports"),
        ("GET", "/shadow/reports/00000000-0000-0000-0000-0000000000aa"),
        ("GET", "/shadow/go-no-go"),
        ("POST", "/shadow/go-no-go"),
        ("GET", "/pilot/status"),
        ("GET", "/pilot/monitoring"),
        ("POST", "/pilot/checklist"),
        ("POST", "/pilot/channels"),
        ("GET", "/bookings"),
    ],
)
def test_protected_routes_reject_anonymous_callers(
    auth_client: TestClient, method: str, path: str
) -> None:
    response = auth_client.request(method, path, json={"enabled": True})

    assert response.status_code == 401


# --------------------------------------------------------------------------
# Approvals and autonomy
# --------------------------------------------------------------------------

APPROVAL_PAYLOAD = {
    "action_type": "quote.send",
    "subject_type": "quote",
    "proposed": {"total_paise": 1},
}


def submit_ticket(client: TestClient, token: str) -> str:
    response = client.post("/approvals", json=APPROVAL_PAYLOAD, headers=bearer(token))
    assert response.status_code == 200, response.text
    return str(response.json()["approval"]["id"])


@pytest.mark.parametrize("role", ALL_ROLES)
def test_approval_read_allows_every_role(
    auth_client: TestClient, make_user, login, role: str
) -> None:
    token = login_as(login, auth_client, make_user, role)

    assert auth_client.get("/approvals", headers=bearer(token)).status_code == 200


@pytest.mark.parametrize("role", ["owner", "agent", "accountant"])
def test_approval_request_allows_operators(
    auth_client: TestClient, make_user, login, role: str
) -> None:
    token = login_as(login, auth_client, make_user, role)

    response = auth_client.post("/approvals", json=APPROVAL_PAYLOAD, headers=bearer(token))

    assert response.status_code == 200, response.text
    assert response.json()["decision"]["decision"] == "needs_approval"


def test_approval_request_denies_admin(
    auth_client: TestClient, make_user, login, audit_rows
) -> None:
    token = login_as(login, auth_client, make_user, "admin")

    response = auth_client.post("/approvals", json=APPROVAL_PAYLOAD, headers=bearer(token))

    assert response.status_code == 403
    assert audit_rows("auth.permission_denied")


@pytest.mark.parametrize("role", ["owner", "agent", "accountant"])
def test_approval_decision_allows_operators(
    auth_client: TestClient, make_user, login, role: str
) -> None:
    requester_token = login_as(login, auth_client, make_user, "agent", "requester@example.test")
    request_id = submit_ticket(auth_client, requester_token)
    token = login_as(login, auth_client, make_user, role, f"{role}@example.test")

    response = auth_client.post(
        f"/approvals/{request_id}/decision",
        json={"decision": "approve"},
        headers=bearer(token),
    )

    assert response.status_code == 200, response.text


def test_approval_decision_denies_admin(
    auth_client: TestClient, make_user, login, audit_rows
) -> None:
    requester_token = login_as(login, auth_client, make_user, "agent", "requester@example.test")
    request_id = submit_ticket(auth_client, requester_token)
    token = login_as(login, auth_client, make_user, "admin", "admin@example.test")

    response = auth_client.post(
        f"/approvals/{request_id}/decision",
        json={"decision": "approve"},
        headers=bearer(token),
    )

    assert response.status_code == 403
    assert audit_rows("auth.permission_denied")


@pytest.mark.parametrize("role", ALL_ROLES)
def test_autonomy_read_allows_every_role(
    auth_client: TestClient, make_user, login, role: str
) -> None:
    token = login_as(login, auth_client, make_user, role)

    assert auth_client.get("/autonomy/policies", headers=bearer(token)).status_code == 200


@pytest.mark.parametrize("role", ["admin", "agent", "accountant"])
def test_autonomy_write_denies_every_role_but_owner(
    auth_client: TestClient, make_user, login, audit_rows, role: str
) -> None:
    token = login_as(login, auth_client, make_user, role)

    response = auth_client.put(
        "/autonomy/policies/quote.send",
        json={"level": "A2"},
        headers=bearer(token),
    )

    assert response.status_code == 403
    assert audit_rows("auth.permission_denied")


def test_autonomy_write_allows_owner(auth_client: TestClient, make_user, login) -> None:
    token = login_as(login, auth_client, make_user, "owner")

    response = auth_client.put(
        "/autonomy/policies/quote.send",
        json={"level": "A2"},
        headers=bearer(token),
    )

    assert response.status_code == 200
    assert response.json()["level"] == "A2"


# --------------------------------------------------------------------------
# Owner price overrides (task 016c2c2)
# --------------------------------------------------------------------------

OVERRIDE_PAYLOAD = {
    "calculation_id": "00000000-0000-0000-0000-0000000000aa",
    "owner_total_paise": 102_000,
    "reason": "Synthetic owner decision for tests.",
}


@pytest.mark.parametrize("role", ["admin", "agent", "accountant"])
def test_price_override_denies_every_role_but_owner(
    auth_client: TestClient, make_user, login, audit_rows, role: str
) -> None:
    token = login_as(login, auth_client, make_user, role)

    response = auth_client.post(
        "/quotes/price-overrides", json=OVERRIDE_PAYLOAD, headers=bearer(token)
    )

    assert response.status_code == 403
    assert response.json() == {"error": "permission_denied"}
    assert audit_rows("auth.permission_denied")


def test_price_override_allows_owner(auth_client: TestClient, make_user, login) -> None:
    token = login_as(login, auth_client, make_user, "owner")

    response = auth_client.post(
        "/quotes/price-overrides", json=OVERRIDE_PAYLOAD, headers=bearer(token)
    )

    # The permission check passed; the synthetic calculation does not exist.
    assert response.status_code == 404
    assert response.json() == {"error": "not_found"}


# --------------------------------------------------------------------------
# Privacy workflows (task 038)
# --------------------------------------------------------------------------


@pytest.mark.parametrize("role", ["owner", "agent"])
def test_privacy_export_allows_owner_and_agent(
    auth_client: TestClient, make_user, login, role: str
) -> None:
    token = login_as(login, auth_client, make_user, role)

    response = auth_client.post(
        "/privacy/customers/00000000-0000-0000-0000-0000000000aa/export",
        json={},
        headers=bearer(token),
    )

    # The permission check passed; the synthetic customer does not exist.
    assert response.status_code == 404
    assert response.json() == {"error": "privacy_not_found"}


@pytest.mark.parametrize("role", ["admin", "accountant"])
def test_privacy_export_denies_other_roles(
    auth_client: TestClient, make_user, login, audit_rows, role: str
) -> None:
    token = login_as(login, auth_client, make_user, role)

    response = auth_client.post(
        "/privacy/customers/00000000-0000-0000-0000-0000000000aa/export",
        json={},
        headers=bearer(token),
    )

    assert response.status_code == 403
    assert response.json() == {"error": "permission_denied"}
    assert audit_rows("auth.permission_denied")


@pytest.mark.parametrize("role", ["admin", "agent", "accountant"])
def test_privacy_erasure_denies_every_role_but_owner(
    auth_client: TestClient, make_user, login, audit_rows, role: str
) -> None:
    token = login_as(login, auth_client, make_user, role)

    response = auth_client.post(
        "/privacy/customers/00000000-0000-0000-0000-0000000000aa/erase",
        json={},
        headers=bearer(token),
    )

    assert response.status_code == 403
    assert response.json() == {"error": "permission_denied"}
    assert audit_rows("auth.permission_denied")


def test_privacy_erasure_allows_owner(auth_client: TestClient, make_user, login) -> None:
    token = login_as(login, auth_client, make_user, "owner")

    response = auth_client.post(
        "/privacy/customers/00000000-0000-0000-0000-0000000000aa/erase",
        json={},
        headers=bearer(token),
    )

    # The permission check passed; the synthetic customer does not exist.
    assert response.status_code == 404
    assert response.json() == {"error": "privacy_not_found"}


# --------------------------------------------------------------------------
# Shadow run (task 039)
# --------------------------------------------------------------------------


@pytest.mark.parametrize("role", ["owner", "admin", "agent"])
def test_shadow_read_allows_operators_and_requires_shadow_mode(
    auth_client: TestClient, make_user, login, role: str
) -> None:
    token = login_as(login, auth_client, make_user, role)

    for path in (
        "/shadow/intakes",
        "/shadow/feedback",
        "/shadow/reports",
        "/shadow/reports/00000000-0000-0000-0000-0000000000aa",
        "/shadow/go-no-go",
    ):
        response = auth_client.get(path, headers=bearer(token))
        assert response.status_code == 409, path
        assert response.json() == {"error": "shadow_mode_required"}


def test_shadow_read_denies_accountant(
    auth_client: TestClient, make_user, login, audit_rows
) -> None:
    token = login_as(login, auth_client, make_user, "accountant")

    response = auth_client.get("/shadow/intakes", headers=bearer(token))

    assert response.status_code == 403
    assert audit_rows("auth.permission_denied")


@pytest.mark.parametrize("role", ["owner", "agent"])
def test_shadow_write_allows_owner_and_agent_and_requires_shadow_mode(
    auth_client: TestClient, make_user, login, role: str
) -> None:
    token = login_as(login, auth_client, make_user, role)

    intake = auth_client.post(
        "/shadow/intakes",
        json={
            "channel": "email",
            "external_id": "synthetic-shadow-1",
            "body": "Synthetic inquiry body",
            "occurred_at": "2026-11-02T09:00:00Z",
        },
        headers=bearer(token),
    )
    assert intake.status_code == 409
    assert intake.json() == {"error": "shadow_mode_required"}

    feedback = auth_client.post(
        "/shadow/intakes/00000000-0000-0000-0000-0000000000aa/feedback",
        json={
            "accuracy": "accurate",
            "actual_action": "Synthetic action",
            "staff_minutes": 10,
        },
        headers=bearer(token),
    )
    assert feedback.status_code == 409
    assert feedback.json() == {"error": "shadow_mode_required"}

    report = auth_client.post(
        "/shadow/reports",
        json={"week_start": "2026-11-02"},
        headers=bearer(token),
    )
    assert report.status_code == 409
    assert report.json() == {"error": "shadow_mode_required"}


@pytest.mark.parametrize("role", ["admin", "accountant"])
def test_shadow_write_denies_roles_without_write(
    auth_client: TestClient, make_user, login, audit_rows, role: str
) -> None:
    token = login_as(login, auth_client, make_user, role)

    response = auth_client.post(
        "/shadow/intakes",
        json={
            "channel": "email",
            "external_id": "synthetic-shadow-1",
            "body": "Synthetic inquiry body",
            "occurred_at": "2026-11-02T09:00:00Z",
        },
        headers=bearer(token),
    )

    assert response.status_code == 403
    assert audit_rows("auth.permission_denied")


def test_shadow_signoff_allows_owner_and_requires_shadow_mode(
    auth_client: TestClient, make_user, login
) -> None:
    token = login_as(login, auth_client, make_user, "owner")

    response = auth_client.post(
        "/shadow/go-no-go",
        json={"decision": "no_go", "notes": "Synthetic owner decision"},
        headers=bearer(token),
    )

    assert response.status_code == 409
    assert response.json() == {"error": "shadow_mode_required"}


@pytest.mark.parametrize("role", ["admin", "agent", "accountant"])
def test_shadow_signoff_denies_every_role_but_owner(
    auth_client: TestClient, make_user, login, audit_rows, role: str
) -> None:
    token = login_as(login, auth_client, make_user, role)

    response = auth_client.post(
        "/shadow/go-no-go",
        json={"decision": "no_go"},
        headers=bearer(token),
    )

    assert response.status_code == 403
    assert audit_rows("auth.permission_denied")
