"""Organization admin routes act only on the caller's active organization.

The request's row-level-security scope comes from the token's active
organization. An admin of two organizations must switch before managing the
other one; being a member of both must not be enough.
"""
from __future__ import annotations

import pytest

from app.models.audit_log import AuditLog
from app.models.organization_membership import MemberRole, OrganizationMembership
from app.services.account_lockout import lockout
from app.services.rate_limiter import limiter

STRONG_PW = "Correct-Horse-Battery-9!"

ADMIN_ROUTES = [
    ("POST", "/members", {"email": "new-person@example.com", "role": "viewer"}),
    ("PATCH", "/members/some-user", {"role": "viewer"}),
    ("DELETE", "/members/some-user", None),
    ("GET", "/api-keys", None),
    ("POST", "/api-keys", {"name": "Warehouse key"}),
    ("DELETE", "/api-keys/some-key", None),
    ("GET", "/api-keys/some-key/usage", None),
    ("POST", "/api-keys/some-key/usage/rebuild-rollups", None),
    ("GET", "/webhook-subscriptions", None),
    (
        "POST",
        "/webhook-subscriptions",
        {"name": "Warehouse", "target_url": "https://8.8.8.8/hook", "event_types": ["deal.created"]},
    ),
    ("PATCH", "/webhook-subscriptions/some-subscription", {"status": "disabled"}),
    ("GET", "/webhook-deliveries", None),
    ("GET", "/webhook-delivery-summary", None),
    ("GET", "/webhook-queue", None),
    ("POST", "/webhook-test-events", {"event_type": "deal.created"}),
    ("POST", "/webhook-deliveries/some-delivery/attempt", None),
    ("POST", "/webhook-deliveries/some-delivery/replay", None),
]


@pytest.fixture(autouse=True)
def _reset_auth_throttles():
    limiter.clear()
    lockout.clear()
    yield
    limiter.clear()
    lockout.clear()


def _register(client, *, email: str, org_name: str) -> dict:
    response = client.post("/auth/register", json={
        "email": email,
        "password": STRONG_PW,
        "full_name": email.split("@")[0].title(),
        "organization_name": org_name,
    })
    assert response.status_code == 201, response.text
    return response.json()


@pytest.mark.parametrize(("method", "suffix", "body"), ADMIN_ROUTES)
def test_admin_of_two_orgs_cannot_manage_the_inactive_one(client, db, method, suffix, body):
    first = _register(client, email="two-org-admin@example.com", org_name="Active Org")
    second = _register(client, email="other-owner@example.com", org_name="Other Org")
    other_org_id = second["organization_id"]
    db.add(OrganizationMembership(
        organization_id=other_org_id,
        user_id=first["user_id"],
        role=MemberRole.admin,
    ))
    db.commit()
    audit_rows_before = db.query(AuditLog).count()

    response = client.request(
        method,
        f"/organizations/{other_org_id}{suffix}",
        headers={"Authorization": f"Bearer {first['access_token']}"},
        **({"json": body} if body is not None else {}),
    )

    assert response.status_code == 403, response.text
    assert response.json()["detail"] == "Cannot act on a different organization"
    assert db.query(AuditLog).count() == audit_rows_before


def test_admin_can_manage_the_other_org_after_switching(client, db):
    first = _register(client, email="switching-admin@example.com", org_name="Start Org")
    second = _register(client, email="second-owner@example.com", org_name="Target Org")
    other_org_id = second["organization_id"]
    db.add(OrganizationMembership(
        organization_id=other_org_id,
        user_id=first["user_id"],
        role=MemberRole.admin,
    ))
    db.commit()

    switched = client.post(
        "/auth/switch-org",
        headers={"Authorization": f"Bearer {first['access_token']}"},
        json={"organization_id": other_org_id},
    )
    assert switched.status_code == 200, switched.text

    response = client.get(
        f"/organizations/{other_org_id}/api-keys",
        headers={"Authorization": f"Bearer {switched.json()['access_token']}"},
    )

    assert response.status_code == 200, response.text


def test_member_of_two_orgs_cannot_list_the_inactive_orgs_members(client, db):
    first = _register(client, email="two-org-viewer@example.com", org_name="Home Org")
    second = _register(client, email="roster-owner@example.com", org_name="Roster Org")
    other_org_id = second["organization_id"]
    db.add(OrganizationMembership(
        organization_id=other_org_id,
        user_id=first["user_id"],
        role=MemberRole.viewer,
    ))
    db.commit()
    headers = {"Authorization": f"Bearer {first['access_token']}"}

    response = client.get(f"/organizations/{other_org_id}/members", headers=headers)

    assert response.status_code == 403, response.text
    assert response.json()["detail"] == "Cannot act on a different organization"

    own = client.get(f"/organizations/{first['organization_id']}/members", headers=headers)
    assert own.status_code == 200, own.text

    switched = client.post("/auth/switch-org", headers=headers, json={"organization_id": other_org_id})
    assert switched.status_code == 200, switched.text
    after = client.get(
        f"/organizations/{other_org_id}/members",
        headers={"Authorization": f"Bearer {switched.json()['access_token']}"},
    )
    assert after.status_code == 200, after.text
    assert len(after.json()) == 2
