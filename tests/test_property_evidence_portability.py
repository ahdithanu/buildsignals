"""Evidence history follows tenant portability and child-first erasure."""

from uuid import uuid4

import pytest

from app.models.property_evidence import PropertyEvidenceClaim
from app.services.rate_limiter import limiter


@pytest.fixture(autouse=True)
def reset_limiter():
    limiter.clear()
    yield
    limiter.clear()


def register(client, label):
    name = f"Synthetic {label} {uuid4().hex[:8]}"
    result = client.post(
        "/v1/auth/register",
        json={
            "email": f"{uuid4().hex}@example.com",
            "password": "SyntheticEvidencePassword82!",
            "full_name": label,
            "organization_name": name,
        },
    )
    assert result.status_code == 201, result.text
    return result.json(), name


def auth(identity):
    return {"Authorization": f"Bearer {identity['access_token']}"}


def subject(client, identity, address):
    files = {
        "file": (
            "synthetic.csv",
            f"address,city,state,unit_count\n{address},Columbus,OH,24\n".encode(),
            "text/csv",
        )
    }
    response = client.post("/v1/property-intake/preview", headers=auth(identity), files=files)
    assert response.status_code == 200, response.text
    response = client.post(
        "/v1/property-intake/commit",
        headers=auth(identity),
        files=files,
        data={"preview_fingerprint": response.json()["preview_fingerprint"]},
    )
    assert response.status_code == 200 and response.json()["imported"] == 1, response.text
    return client.get("/v1/property-intake", headers=auth(identity)).json()["items"][0]["id"]


def claim(client, identity, pid):
    response = client.post(
        f"/v1/property-evidence/{pid}/claims",
        headers=auth(identity),
        json={
            "fact_key": "unit_count",
            "value": 25,
            "source_name": "Synthetic document",
            "source_reference": "Synthetic page 2",
            "checked_date": "2026-01-02",
            "as_of_date": "2026-01-01",
            "property_match": "unconfirmed",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["claim"]


def test_original_withdrawn_evidence_export_then_child_first_erasure(client, db):
    owner, name = register(client, "Owner")
    foreign, _ = register(client, "Foreign")
    pid = subject(client, owner, "100 Synthetic Owner Street")
    otherpid = subject(client, foreign, "200 Synthetic Foreign Street")
    evidence = claim(client, owner, pid)
    other = claim(client, foreign, otherpid)
    response = client.post(
        f"/v1/property-evidence/{pid}/claims/{evidence['id']}/withdraw",
        headers=auth(owner),
        json={"reason": "Synthetic correction; preserve source history"},
    )
    assert response.status_code == 200, response.text
    response = client.get(
        f"/v1/organizations/{owner['organization_id']}/export", headers=auth(owner)
    )
    assert response.status_code == 200, response.text
    rows = response.json()["property_evidence_claims"]
    assert len(rows) == 1 and rows[0]["id"] == evidence["id"]
    assert rows[0]["value"] == 25 and rows[0]["source_reference"] == "Synthetic page 2"
    assert rows[0]["as_of_date"] == "2026-01-01" and rows[0]["checked_date"] == "2026-01-02"
    assert rows[0]["withdrawn_at"] and rows[0]["withdrawal_reason"].startswith(
        "Synthetic correction"
    )
    assert other["id"] not in response.text
    response = client.post(
        f"/v1/organizations/{owner['organization_id']}/delete",
        headers=auth(owner),
        json={"confirm": name},
    )
    assert response.status_code == 200, response.text
    assert response.json()["rows_deleted"]["property_evidence_claims"] == 1
    assert (
        db.query(PropertyEvidenceClaim).filter_by(organization_id=owner["organization_id"]).count()
        == 0
    )
    assert (
        db.query(PropertyEvidenceClaim)
        .filter_by(organization_id=foreign["organization_id"])
        .count()
        == 1
    )


def test_auth_errors_are_uncacheable(client):
    response = client.get("/v1/property-evidence/unavailable-property")
    assert response.status_code == 401
    assert response.headers["cache-control"] == "no-store"
