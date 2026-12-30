"""Imported research properties follow existing tenant export/erasure rules."""

from uuid import uuid4

import pytest

from app.models.property_intake import PropertyIntakeRecord
from app.services.rate_limiter import limiter


@pytest.fixture(autouse=True)
def isolated_limiter():
    limiter.clear()
    yield
    limiter.clear()


def register(client, label):
    name = f"Synthetic {label} {uuid4().hex[:8]}"
    response = client.post(
        "/v1/auth/register",
        json={
            "email": f"{uuid4().hex}@example.com",
            "password": "SyntheticPropertyPassword42!",
            "full_name": label,
            "organization_name": name,
        },
    )
    assert response.status_code == 201, response.text
    return response.json(), name


def auth(identity):
    return {"Authorization": f"Bearer {identity['access_token']}"}


def import_one(client, identity, address):
    content = (
        f"address,city,state,source_reference\n{address},Columbus,OH,Synthetic document reference\n"
    )
    files = {"file": ("synthetic.csv", content.encode(), "text/csv")}
    preview = client.post("/v1/property-intake/preview", headers=auth(identity), files=files)
    assert preview.status_code == 200, preview.text
    committed = client.post(
        "/v1/property-intake/commit",
        headers=auth(identity),
        files=files,
        data={"preview_fingerprint": preview.json()["preview_fingerprint"]},
    )
    assert committed.status_code == 200, committed.text
    assert committed.json()["imported"] == 1


def test_property_sources_in_org_export_and_owned_erasure_only(client, db):
    owner, name = register(client, "Owner")
    foreign, _ = register(client, "Foreign")
    import_one(client, owner, "100 Synthetic Owner Street")
    import_one(client, foreign, "200 Synthetic Foreign Street")
    exported = client.get(
        f"/v1/organizations/{owner['organization_id']}/export", headers=auth(owner)
    )
    assert exported.status_code == 200, exported.text
    properties = exported.json()["property_intake_records"]
    assert len(properties) == 1
    assert properties[0]["address"] == "100 Synthetic Owner Street"
    assert properties[0]["source_reference"] == "Synthetic document reference"
    assert "Synthetic Foreign" not in exported.text
    forbidden = client.get(
        f"/v1/organizations/{owner['organization_id']}/export", headers=auth(foreign)
    )
    assert forbidden.status_code == 403
    deleted = client.post(
        f"/v1/organizations/{owner['organization_id']}/delete",
        headers=auth(owner),
        json={"confirm": name},
    )
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["rows_deleted"]["property_intake_records"] == 1
    assert (
        db.query(PropertyIntakeRecord).filter_by(organization_id=owner["organization_id"]).count()
        == 0
    )
    assert (
        db.query(PropertyIntakeRecord).filter_by(organization_id=foreign["organization_id"]).count()
        == 1
    )
