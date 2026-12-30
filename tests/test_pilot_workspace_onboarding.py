"""Synthetic acceptance for explicitly granted writable customer workspaces."""

from __future__ import annotations

import pytest

from app.models.organization import Organization
from app.models.user import User
from app.services.account_lockout import lockout
from app.services.rate_limiter import limiter
from app.services.security import decode_access_token


@pytest.fixture(autouse=True)
def strict_sessions(monkeypatch):
    monkeypatch.setattr("app.middleware.auth_context.ALLOW_ANONYMOUS", False)
    limiter.clear()
    lockout.clear()
    yield
    limiter.clear()
    lockout.clear()


def register(client, name):
    result = client.post(
        "/v1/auth/register",
        json={
            "email": f"{name}@example.com",
            "password": "CorrectHorseBattery42",
            "full_name": name,
            "organization_name": f"Synthetic {name}",
        },
    )
    assert result.status_code == 201, result.text
    return result.json()


def headers(identity):
    return {"Authorization": f"Bearer {identity['access_token']}"}


def grant(client, owner, member):
    result = client.post(
        f"/v1/organizations/{owner['organization_id']}/members",
        headers=headers(owner),
        json={"email": f"{member}@example.com", "role": "editor"},
    )
    assert result.status_code == 201, result.text


def test_switch_preserves_revocation_version_and_refresh_workspace(client, db):
    owner = register(client, "pilot-owner")
    customer = register(client, "pilot-customer")
    foreign = register(client, "pilot-foreign")
    grant(client, owner, "pilot-customer")
    listed = client.get("/v1/organizations/me", headers=headers(customer))
    assert listed.status_code == 200, listed.text
    memberships = {row["organization"]["id"]: row["role"] for row in listed.json()}
    assert memberships == {customer["organization_id"]: "admin", owner["organization_id"]: "editor"}
    assert foreign["organization_id"] not in memberships
    user = db.get(User, customer["user_id"])
    user.token_version = 3
    db.commit()
    switched = client.post(
        "/v1/auth/switch-org",
        headers=headers(customer),
        json={
            "organization_id": owner["organization_id"],
        },
    )
    assert switched.status_code == 200, switched.text
    identity = switched.json()
    assert identity["role"] == "editor"
    assert decode_access_token(identity["access_token"])["tv"] == 3
    refreshed = client.post("/v1/auth/refresh")
    assert refreshed.status_code == 200, refreshed.text
    assert refreshed.json()["organization_id"] == owner["organization_id"]
    assert refreshed.json()["role"] == "editor"
    assert decode_access_token(refreshed.json()["access_token"])["tv"] == 3


def test_inactive_workspace_is_hidden_and_cannot_be_selected(client, db):
    owner = register(client, "inactive-owner")
    customer = register(client, "active-customer")
    grant(client, owner, "active-customer")
    organization = db.get(Organization, owner["organization_id"])
    organization.is_active = False
    db.commit()
    listed = client.get("/v1/organizations/me", headers=headers(customer))
    assert listed.status_code == 200, listed.text
    assert [row["organization"]["id"] for row in listed.json()] == [customer["organization_id"]]
    switched = client.post(
        "/v1/auth/switch-org",
        headers=headers(customer),
        json={
            "organization_id": owner["organization_id"],
        },
    )
    assert switched.status_code == 403
    assert client.get("/v1/auth/me", headers=headers(owner)).status_code == 403


def test_inactive_target_cannot_be_administered_from_another_workspace(client, db):
    owner = register(client, "owner-both")
    other = register(client, "other-admin")
    newcomer = register(client, "new-teammate")
    granted = client.post(
        f"/v1/organizations/{owner['organization_id']}/members",
        headers=headers(owner),
        json={"email": "other-admin@example.com", "role": "admin"},
    )
    assert granted.status_code == 201, granted.text
    db.get(Organization, owner["organization_id"]).is_active = False
    db.commit()
    result = client.post(
        f"/v1/organizations/{owner['organization_id']}/members",
        headers=headers(other),
        json={"email": "new-teammate@example.com", "role": "editor"},
    )
    assert result.status_code == 403
    assert client.get("/v1/auth/me", headers=headers(newcomer)).status_code == 200


def test_ungranted_workspace_cannot_be_selected(client):
    owner = register(client, "private-owner")
    customer = register(client, "ungranted-customer")
    result = client.post(
        "/v1/auth/switch-org",
        headers=headers(customer),
        json={
            "organization_id": owner["organization_id"],
        },
    )
    assert result.status_code == 403


def test_login_uses_active_membership_when_default_workspace_is_inactive(client, db):
    owner = register(client, "active-team")
    customer = register(client, "inactive-personal")
    grant(client, owner, "inactive-personal")
    db.get(Organization, customer["organization_id"]).is_active = False
    db.commit()
    result = client.post(
        "/v1/auth/login",
        json={
            "email": "inactive-personal@example.com",
            "password": "CorrectHorseBattery42",
        },
    )
    assert result.status_code == 200, result.text
    assert result.json()["organization_id"] == owner["organization_id"]
    assert result.json()["role"] == "editor"
    refreshed = client.post("/v1/auth/refresh")
    assert refreshed.status_code == 200, refreshed.text
    assert refreshed.json()["organization_id"] == owner["organization_id"]


def test_login_denies_account_without_active_workspace(client, db):
    customer = register(client, "no-active-workspace")
    db.get(Organization, customer["organization_id"]).is_active = False
    db.commit()
    result = client.post(
        "/v1/auth/login",
        json={
            "email": "no-active-workspace@example.com",
            "password": "CorrectHorseBattery42",
        },
    )
    assert result.status_code == 403
    assert result.json()["detail"] == "User has no active organization membership"
    assert "set-cookie" not in result.headers


def test_refresh_denies_inactive_workspace_without_switching_to_active_team(client, db):
    owner = register(client, "remaining-active")
    customer = register(client, "refresh-inactive")
    grant(client, owner, "refresh-inactive")
    # The registration cookie still targets the customer's personal workspace.
    db.get(Organization, customer["organization_id"]).is_active = False
    db.commit()
    result = client.post("/v1/auth/refresh")
    assert result.status_code == 401
    assert result.json()["detail"] == "Organization no longer active"
    assert "Max-Age=0" in result.headers["set-cookie"]
    assert "access_token" not in result.json()
