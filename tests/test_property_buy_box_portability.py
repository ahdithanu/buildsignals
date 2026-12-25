"""The research criteria stay separate and follow tenant export/erasure."""

from uuid import uuid4

import pytest

from app.models.property_buy_box import PropertyBuyBox
from app.services.rate_limiter import limiter


@pytest.fixture(autouse=True)
def reset_limiter():
    limiter.clear()
    yield
    limiter.clear()


def register(client, label):
    name = f"Synthetic {label} {uuid4().hex[:8]}"
    response = client.post(
        "/v1/auth/register",
        json={
            "email": f"{uuid4().hex}@example.com",
            "password": "SyntheticBuyBoxPassword42!",
            "full_name": label,
            "organization_name": name,
        },
    )
    assert response.status_code == 201, response.text
    return response.json(), name


def auth(identity):
    return {"Authorization": f"Bearer {identity['access_token']}"}


def save(client, identity, label):
    response = client.put(
        "/v1/property-buy-box",
        headers=auth(identity),
        json={
            "name": label,
            "state": "OH",
            "county": "Franklin",
            "min_units": 20,
            "max_units": 100,
            "expected_version": 0,
        },
    )
    assert response.status_code == 200, response.text
    return response.json()["buy_box"]


def test_property_box_export_and_erasure_are_tenant_scoped(client, db):
    owner, name = register(client, "Owner")
    foreign, _ = register(client, "Foreign")
    box = save(client, owner, "Synthetic owner criteria")
    other = save(client, foreign, "Synthetic foreign criteria")
    exported = client.get(
        f"/v1/organizations/{owner['organization_id']}/export", headers=auth(owner)
    )
    assert exported.status_code == 200, exported.text
    rows = exported.json()["property_buy_boxes"]
    assert len(rows) == 1 and rows[0]["id"] == box["id"]
    assert rows[0]["min_units"] == 20 and rows[0]["max_units"] == 100
    assert rows[0]["version"] == box["version"]
    assert other["id"] not in exported.text
    assert (
        client.get(
            f"/v1/organizations/{owner['organization_id']}/export", headers=auth(foreign)
        ).status_code
        == 403
    )
    deleted = client.post(
        f"/v1/organizations/{owner['organization_id']}/delete",
        headers=auth(owner),
        json={"confirm": name},
    )
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["rows_deleted"]["property_buy_boxes"] == 1
    assert db.query(PropertyBuyBox).filter_by(organization_id=owner["organization_id"]).count() == 0
    assert (
        db.query(PropertyBuyBox).filter_by(organization_id=foreign["organization_id"]).count() == 1
    )


def test_unauthenticated_box_response_is_not_cacheable(client):
    response = client.get("/v1/property-buy-box")
    assert response.status_code == 401
    assert response.headers["cache-control"] == "no-store"
