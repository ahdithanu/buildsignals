"""Synthetic property-list intake, with no deal/underwriting side effects."""

import csv
import io
from unittest.mock import patch

import pytest
from sqlalchemy.exc import IntegrityError

from app.models.deal import Deal
from app.models.deal_assumptions import DealAssumptions
from app.models.deal_outputs import DealOutputs
from app.models.property_intake import PropertyIntakeRecord
from app.services.account_lockout import lockout
from app.services.property_intake import HEADERS, MAX_BYTES, MAX_ROWS
from app.services.rate_limiter import limiter


@pytest.fixture(autouse=True)
def strict(monkeypatch):
    monkeypatch.setattr("app.middleware.auth_context.ALLOW_ANONYMOUS", False)
    limiter.clear()
    lockout.clear()
    yield
    limiter.clear()
    lockout.clear()


def register(client, name="owner"):
    response = client.post(
        "/v1/auth/register",
        json={
            "email": f"{name}@example.com",
            "password": "SyntheticIntakePassword42!",
            "full_name": name,
            "organization_name": "Synthetic " + name,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def auth(identity):
    return {"Authorization": "Bearer " + identity["access_token"]}


def record(**changes):
    return {
        "address": "10 Synthetic Street",
        "city": "Columbus",
        "state": "OH",
        "county": "Franklin",
        "parcel_id": "SYNTHETIC-01",
        "unit_count": "24",
        "owner_of_record": "Synthetic Owner LLC",
        "source_name": "Customer list",
        "source_record_id": "ROW-1",
        "source_reference": "document: customer list p1",
        "checked_date": "2026-01-01",
        **changes,
    }


def content(*records):
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=HEADERS)
    writer.writeheader()
    writer.writerows(records)
    return output.getvalue().encode()


def preview(client, identity, data):
    return client.post(
        "/v1/property-intake/preview",
        headers=auth(identity),
        files={"file": ("properties.csv", data, "text/csv")},
    )


def commit(client, identity, data, fingerprint=None):
    if fingerprint is None:
        response = preview(client, identity, data)
        assert response.status_code == 200, response.text
        fingerprint = response.json()["preview_fingerprint"]
    return client.post(
        "/v1/property-intake/commit",
        headers=auth(identity),
        data={"preview_fingerprint": fingerprint},
        files={"file": ("properties.csv", data, "text/csv")},
    )


def test_preview_commit_reimport_and_underwriting_unchanged(client, db):
    identity = register(client)
    saved = client.post(
        "/v1/deals",
        headers=auth(identity),
        json={"name": "Existing synthetic deal", "asking_price": 500000},
    )
    assert saved.status_code == 201
    before = saved.json()
    counts = [db.query(model).count() for model in (Deal, DealAssumptions, DealOutputs)]
    blob = b"\xef\xbb\xbf" + content(record())
    result = preview(client, identity, blob)
    assert result.status_code == 200, result.text
    assert result.headers["cache-control"] == "no-store"
    assert result.json()["summary"] == {"new": 1, "duplicate": 0, "conflict": 0, "invalid": 0}
    assert result.json()["rows"][0]["row_number"] == 2
    assert db.query(PropertyIntakeRecord).count() == 0
    imported = commit(client, identity, blob, result.json()["preview_fingerprint"])
    assert imported.status_code == 200 and imported.json()["imported"] == 1
    listed = client.get("/v1/property-intake", headers=auth(identity)).json()
    assert len(listed["items"]) == 1
    item = listed["items"][0]
    assert item["source_reference"] == "document: customer list p1"
    assert item["evidence_status"] == "unreviewed" and item["independently_verified"] is False
    again = commit(client, identity, blob)
    assert again.status_code == 200 and again.json()["imported"] == 0
    assert again.json()["summary"]["duplicate"] == 1
    assert [db.query(model).count() for model in (Deal, DealAssumptions, DealOutputs)] == counts
    assert client.get(f"/v1/deals/{before['id']}", headers=auth(identity)).json() == before
    assert db.query(PropertyIntakeRecord).one().author_id == identity["user_id"]


def test_mixed_rows_and_all_conflicting_rows_are_blocked(client, db):
    identity = register(client)
    blob = content(
        record(),
        record(),
        record(address="20 Another", parcel_id="OTHER", unit_count="1.5"),
        record(address="30 Conflict", parcel_id="CONFLICT", owner_of_record="One"),
        record(address="30 Conflict", parcel_id="CONFLICT", owner_of_record="Two"),
    )
    checked = preview(client, identity, blob).json()
    assert [row["status"] for row in checked["rows"]] == [
        "new",
        "duplicate",
        "invalid",
        "conflict",
        "conflict",
    ]
    assert checked["rows"][2]["row_number"] == 4 and "unit_count" in " ".join(
        checked["rows"][2]["messages"]
    )
    assert commit(client, identity, blob).json()["imported"] == 1
    assert db.query(PropertyIntakeRecord).count() == 1


def test_conflicting_existing_identity_never_overwrites_and_zip_is_not_identity(client, db):
    identity = register(client)
    assert commit(client, identity, content(record())).json()["imported"] == 1
    for row in [
        record(owner_of_record="Different"),
        record(zip_code="43215"),
        record(address="Other alias"),
    ]:
        result = preview(client, identity, content(row)).json()
        assert result["summary"]["conflict"] == 1
        assert commit(client, identity, content(row)).json()["imported"] == 0
    assert db.query(PropertyIntakeRecord).count() == 1
    assert db.query(PropertyIntakeRecord).one().owner_of_record == "Synthetic Owner LLC"


def test_stale_file_workspace_and_list_change_refuse_atomically(client, db):
    owner, other = register(client), register(client, "other")
    blob = content(record())
    fingerprint = preview(client, owner, blob).json()["preview_fingerprint"]
    assert commit(client, other, blob, fingerprint).status_code == 409
    assert commit(client, owner, content(record(address="Changed")), fingerprint).status_code == 409
    assert commit(client, owner, blob, fingerprint).json()["imported"] == 1
    assert commit(client, owner, blob, fingerprint).status_code == 409
    assert db.query(PropertyIntakeRecord).count() == 1


def test_tenant_isolation_viewer_and_public_session_denials(client, db):
    owner, outsider = register(client), register(client, "outsider")
    blob = content(record())
    assert commit(client, owner, blob).json()["imported"] == 1
    property_id = client.get("/v1/property-intake", headers=auth(owner)).json()["items"][0]["id"]
    assert client.get("/v1/property-intake", headers=auth(outsider)).json()["items"] == []
    assert (
        client.get(f"/v1/property-intake/{property_id}", headers=auth(outsider)).status_code == 404
    )
    assert client.get("/v1/property-intake").status_code == 401
    grant = client.post(
        f"/v1/organizations/{owner['organization_id']}/members",
        headers=auth(owner),
        json={"email": "outsider@example.com", "role": "viewer"},
    )
    assert grant.status_code == 201
    viewer = client.post(
        "/v1/auth/switch-org",
        headers=auth(outsider),
        json={"organization_id": owner["organization_id"]},
    ).json()
    checked = preview(client, viewer, blob)
    assert checked.status_code == 200
    assert commit(client, viewer, blob, checked.json()["preview_fingerprint"]).status_code == 403
    assert client.get(f"/v1/property-intake/{property_id}", headers=auth(viewer)).status_code == 200


@pytest.mark.parametrize(
    "blob,status",
    [
        (b"", 422),
        (b"address,city,state,state\na,b,OH,OH", 422),
        (b"address,city,state,unexpected\na,b,OH,x", 422),
        (b"address,state\na,OH", 422),
        (b"address,city,state\n\xff,x,OH", 422),
        (b"address,city,state\na,\x00,OH", 422),
        (b'address,city,state\n"unterminated,x,OH', 422),
        (b"x" * (MAX_BYTES + 1), 413),
    ],
)
def test_file_errors_are_bounded_and_never_write(client, db, blob, status):
    identity = register(client)
    result = preview(client, identity, blob)
    assert result.status_code == status, result.text
    assert db.query(PropertyIntakeRecord).count() == 0


def test_row_bound_and_required_validation(client, db):
    identity = register(client)
    assert (
        preview(client, identity, content(*[record() for _ in range(MAX_ROWS + 1)])).status_code
        == 413
    )
    blob = content(
        record(address="", parcel_id="P", county="", checked_date="01/01/2026"),
        record(address="Other", state="XX", unit_count="-1"),
        record(address="Third", checked_date="2999-01-01"),
        record(address="Fourth", unit_count="1000001"),
    )
    result = preview(client, identity, blob).json()
    assert result["summary"]["invalid"] == 4
    assert all(row["messages"] and row["property"] is None for row in result["rows"])


def test_quoted_multiline_physical_rows_and_distinct_apartments(client):
    identity = register(client)
    blob = content(
        record(
            address="10 Synthetic, Unit 1", parcel_id="P1", source_reference="document: page\n2"
        ),
        record(address="10 Synthetic, Unit 2", parcel_id="P2"),
        record(address="", parcel_id="P3"),
    )
    result = preview(client, identity, blob).json()
    assert [row["row_number"] for row in result["rows"]] == [2, 4, 5]
    assert [row["status"] for row in result["rows"]] == ["new", "new", "invalid"]
    assert commit(client, identity, blob).json()["imported"] == 2


def test_export_template_and_pagination_preserve_sources_safely(client):
    identity = register(client)
    blob = content(
        record(owner_of_record='=HYPERLINK("bad")'), record(address="Another", parcel_id="P2")
    )
    assert commit(client, identity, blob).json()["imported"] == 2
    template = client.get("/v1/property-intake/template", headers=auth(identity))
    assert next(csv.reader(io.StringIO(template.text))) == list(HEADERS)
    listed = client.get("/v1/property-intake?limit=1", headers=auth(identity)).json()
    assert len(listed["items"]) == 1 and listed["has_more"] is True and listed["next_offset"] == 1
    assert (
        client.get("/v1/property-intake?limit=1&offset=1", headers=auth(identity)).json()[
            "has_more"
        ]
        is False
    )
    export = client.get("/v1/property-intake/export?limit=1", headers=auth(identity))
    assert export.headers["x-has-more"] == "true"
    rows = list(
        csv.DictReader(
            io.StringIO(client.get("/v1/property-intake/export", headers=auth(identity)).text)
        )
    )
    assert any(row["owner_of_record"].startswith("'=HYPERLINK") for row in rows)
    assert rows[0]["source_reference"] == "document: customer list p1"


def test_uniqueness_race_rolls_back_all_new_rows(client, db):
    identity = register(client)
    blob = content(record())
    checked = preview(client, identity, blob).json()
    with patch(
        "sqlalchemy.orm.Session.commit",
        side_effect=IntegrityError("synthetic", {}, Exception("synthetic")),
    ):
        result = commit(client, identity, blob, checked["preview_fingerprint"])
    assert result.status_code == 409
    assert db.query(PropertyIntakeRecord).count() == 0


def test_public_demo_session_cannot_call_intake(client, monkeypatch):
    from app import config
    from app.services.demo_access import DEMO_ORG_ID, DEMO_USER_ID
    from app.services.security import create_access_token

    monkeypatch.setattr(config, "DEMO_ENABLED", True)
    token = create_access_token(user_id=DEMO_USER_ID, org_id=DEMO_ORG_ID, demo=True)
    headers = {"Authorization": "Bearer " + token}
    assert client.get("/v1/property-intake", headers=headers).status_code == 403
    assert client.get("/v1/property-intake/template", headers=headers).status_code == 403
    assert (
        client.post(
            "/v1/property-intake/preview",
            headers=headers,
            files={"file": ("synthetic.csv", content(record()), "text/csv")},
        ).status_code
        == 403
    )


def test_export_page_matches_list_order_and_reports_all_omitted_rows(client, db):
    from datetime import datetime, timezone

    identity = register(client)
    assert (
        commit(
            client, identity, content(record(), record(address="Another", parcel_id="P2"))
        ).json()["imported"]
        == 2
    )
    records = db.query(PropertyIntakeRecord).order_by(PropertyIntakeRecord.address).all()
    records[0].created_at = datetime(2026, 1, 1, tzinfo=timezone.utc)
    records[1].created_at = datetime(2026, 2, 1, tzinfo=timezone.utc)
    db.commit()
    page = client.get("/v1/property-intake?limit=1&offset=1", headers=auth(identity)).json()
    exported = client.get("/v1/property-intake/export?limit=1&offset=1", headers=auth(identity))
    exported_rows = list(csv.DictReader(io.StringIO(exported.text)))
    assert [row["address"] for row in exported_rows] == [row["address"] for row in page["items"]]
    assert exported.headers["x-exported-count"] == "1"
    assert exported.headers["x-omitted-count"] == "1"
    assert exported.headers["x-has-more"] == "false"


def test_two_existing_identity_matches_are_conflict(client, db):
    identity = register(client)
    assert (
        commit(
            client, identity, content(record(), record(address="Other address", parcel_id="OTHER"))
        ).json()["imported"]
        == 2
    )
    collision = content(record(parcel_id="OTHER"))
    checked = preview(client, identity, collision).json()
    assert checked["summary"]["conflict"] == 1
    assert commit(client, identity, collision).json()["imported"] == 0
    assert db.query(PropertyIntakeRecord).count() == 2


def test_source_record_identity_requires_namespace_and_missing_units_stay_missing(client):
    identity = register(client)
    result = preview(client, identity, content(record(source_name=""))).json()
    assert result["summary"]["invalid"] == 1
    assert "source_name" in " ".join(result["rows"][0]["messages"])
    missing = content(
        record(unit_count="", parcel_id="", county="", source_record_id="", checked_date="")
    )
    assert commit(client, identity, missing).json()["imported"] == 1
    item = client.get("/v1/property-intake", headers=auth(identity)).json()["items"][0]
    assert item["unit_count"] is None and item["checked_date"] is None
