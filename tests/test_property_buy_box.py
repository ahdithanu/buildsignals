"""Synthetic saved property fit is separate from legacy deal underwriting."""

import csv
import io
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from sqlalchemy.exc import IntegrityError

from app.models.buy_box import BuyBox
from app.models.deal import Deal
from app.models.deal_assumptions import DealAssumptions
from app.models.deal_outputs import DealOutputs
from app.models.property_buy_box import PropertyBuyBox
from app.schemas.property_buy_box import PropertyBuyBoxSave
from app.services.account_lockout import lockout
from app.services.property_buy_box import evaluate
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
    r = client.post(
        "/v1/auth/register",
        json={
            "email": f"{name}@example.com",
            "password": "SyntheticBuyBoxPassword42!",
            "full_name": name,
            "organization_name": "Synthetic " + name,
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


def auth(identity):
    return {"Authorization": "Bearer " + identity["access_token"]}


def criteria(**changes):
    return {
        "name": "Ohio pilot",
        "state": "OH",
        "county": "Franklin",
        "min_units": 20,
        "max_units": 100,
        "expected_version": 0,
        **changes,
    }


def save(client, identity, **changes):
    return client.put("/v1/property-buy-box", headers=auth(identity), json=criteria(**changes))


def imported(client, identity, rows):
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(
        stream, fieldnames=["address", "city", "state", "county", "unit_count", "source_reference"]
    )
    writer.writeheader()
    writer.writerows(rows)
    files = {"file": ("synthetic.csv", stream.getvalue().encode(), "text/csv")}
    p = client.post("/v1/property-intake/preview", headers=auth(identity), files=files)
    assert p.status_code == 200, p.text
    r = client.post(
        "/v1/property-intake/commit",
        headers=auth(identity),
        files=files,
        data={"preview_fingerprint": p.json()["preview_fingerprint"]},
    )
    assert r.status_code == 200, r.text
    return r


def row(units=24, county="Franklin", state="OH", address="100 Synthetic Street"):
    return {
        "address": address,
        "city": "Columbus",
        "state": state,
        "county": county,
        "unit_count": units,
        "source_reference": "Synthetic document page 2",
    }


def test_no_box_is_not_configured_and_does_not_persist_evaluation(client, db):
    owner = register(client)
    imported(client, owner, [row()])
    assert client.get("/v1/property-buy-box", headers=auth(owner)).json() == {"buy_box": None}
    result = client.get("/v1/property-buy-box/properties", headers=auth(owner))
    assert result.status_code == 200
    assert result.json()["items"][0]["fit"]["status"] == "not_configured"
    assert db.query(PropertyBuyBox).count() == 0
    assert (
        client.get(
            "/v1/property-buy-box/export?expected_version=0", headers=auth(owner)
        ).status_code
        == 200
    )


@pytest.mark.parametrize(
    "units,status",
    [
        (20, "fit"),
        (100, "fit"),
        (19, "excluded"),
        (101, "excluded"),
        (None, "unknown"),
        (0, "excluded"),
    ],
)
def test_inclusive_units_missing_and_zero(units, status):
    box = SimpleNamespace(
        id="box", version=1, state="OH", county="Franklin", min_units=20, max_units=100
    )
    result = evaluate(SimpleNamespace(state="OH", county="Franklin", unit_count=units), box)
    assert result.status == status
    assert result.checks[2].actual == units
    assert result.buy_box_version == 1 and result.method == "property-buy-box-v1"


def test_zero_range_and_no_numeric_criterion_are_distinct():
    box = SimpleNamespace(id="box", version=1, state=None, county=None, min_units=0, max_units=0)
    assert evaluate(SimpleNamespace(state="OH", county=None, unit_count=0), box).status == "fit"
    assert (
        evaluate(SimpleNamespace(state="OH", county=None, unit_count=None), box).status == "unknown"
    )
    box.min_units = box.max_units = None
    box.state = "OH"
    result = evaluate(SimpleNamespace(state="OH", county=None, unit_count=None), box)
    assert result.status == "fit" and result.checks[2].status == "not_applied"


def test_county_bound_to_state_missing_and_exclusion_precedence():
    box = SimpleNamespace(
        id="box", version=2, state="OH", county="Franklin", min_units=20, max_units=100
    )
    missing = evaluate(SimpleNamespace(state="OH", county=None, unit_count=24), box)
    assert missing.status == "unknown" and missing.checks[1].status == "unknown"
    excluded = evaluate(SimpleNamespace(state="TN", county="Franklin", unit_count=None), box)
    assert (
        excluded.status == "excluded"
        and excluded.checks[1].status == "excluded"
        and excluded.checks[2].status == "unknown"
    )
    assert (
        evaluate(SimpleNamespace(state="oh", county="  FRANKLIN  ", unit_count=20), box).status
        == "fit"
    )


@pytest.mark.parametrize(
    "changes",
    [
        {"state": None, "county": None, "min_units": None, "max_units": None},
        {"name": "  "},
        {"state": None},
        {"min_units": 101, "max_units": 20},
        {"min_units": True},
        {"min_units": "20"},
        {"min_units": 20.0},
        {"expected_version": True},
        {"expected_version": -1},
        {"state": "XX"},
        {"max_units": 1000001},
    ],
)
def test_invalid_criteria_are_rejected_without_saving(client, db, changes):
    owner = register(client)
    response = save(client, owner, **changes)
    assert response.status_code == 422, response.text
    assert db.query(PropertyBuyBox).count() == 0


def test_save_reload_cas_stale_and_export_version_binding(client, db):
    owner = register(client)
    first = save(client, owner)
    assert first.status_code == 200, first.text
    box = first.json()["buy_box"]
    assert box["version"] == 1
    assert client.get("/v1/property-buy-box", headers=auth(owner)).json()["buy_box"] == box
    assert save(client, owner, name="Accidental duplicate").status_code == 409
    assert save(client, owner, expected_version=1, name="Revised").json()["buy_box"]["version"] == 2
    assert save(client, owner, expected_version=1, name="Stale editor").status_code == 409
    assert (
        client.get("/v1/property-buy-box", headers=auth(owner)).json()["buy_box"]["name"]
        == "Revised"
    )
    assert (
        client.get(
            "/v1/property-buy-box/export?expected_version=1", headers=auth(owner)
        ).status_code
        == 409
    )
    assert (
        client.get(
            "/v1/property-buy-box/export?expected_version=2", headers=auth(owner)
        ).status_code
        == 200
    )
    assert db.query(PropertyBuyBox).count() == 1


def test_scoped_evaluation_export_and_legacy_underwriting_unchanged(client, db):
    owner = register(client)
    other = register(client, "foreign")
    saved = client.post(
        "/v1/deals",
        headers=auth(owner),
        json={"name": "Existing synthetic deal", "asking_price": 950000},
    )
    assert saved.status_code == 201
    before = saved.json()
    legacy = BuyBox(
        organization_id=owner["organization_id"], asset_type="multifamily", min_irr=0.15
    )
    db.add(legacy)
    db.commit()
    legacy_id = legacy.id
    counts = [db.query(model).count() for model in (Deal, DealAssumptions, DealOutputs, BuyBox)]
    imported(client, owner, [row(20, address="100 Synthetic"), row(None, address="101 Synthetic")])
    created = save(client, owner, name="=SUM(A1)")
    assert created.status_code == 200
    result = client.get("/v1/property-buy-box/properties?limit=1", headers=auth(owner))
    assert result.status_code == 200
    payload = result.json()
    assert payload["has_more"] and payload["next_offset"] == 1
    assert payload["items"][0]["fit"]["buy_box_id"] == payload["buy_box"]["id"]
    assert payload["items"][0]["fit"]["buy_box_version"] == payload["buy_box"]["version"]
    assert payload["items"][0]["property"]["independently_verified"] is False
    exported = client.get(
        "/v1/property-buy-box/export?limit=1&expected_version=1", headers=auth(owner)
    )
    assert exported.status_code == 200
    lines = list(csv.DictReader(io.StringIO(exported.text)))
    assert len(lines) == 1
    assert lines[0]["source_reference"] == "Synthetic document page 2"
    assert lines[0]["evidence_status"] == "unreviewed"
    assert lines[0]["independently_verified"] == "false"
    assert lines[0]["buy_box_name"] == "'=SUM(A1)" and lines[0]["buy_box_version"] == "1"
    assert lines[0]["buy_box_min_units"] == "20" and lines[0]["buy_box_county"] == "Franklin"
    assert lines[0]["fit_status"] == payload["items"][0]["fit"]["status"]
    assert (
        exported.headers["x-exported-count"] == "1" and exported.headers["x-omitted-count"] == "1"
    )
    assert client.get("/v1/property-buy-box", headers=auth(other)).json() == {"buy_box": None}
    assert client.get("/v1/property-buy-box/properties", headers=auth(other)).json()["items"] == []
    assert (
        client.get(
            "/v1/property-buy-box/export?expected_version=1", headers=auth(other)
        ).status_code
        == 409
    )
    assert [
        db.query(model).count() for model in (Deal, DealAssumptions, DealOutputs, BuyBox)
    ] == counts
    assert db.get(BuyBox, legacy_id).min_irr == 0.15
    assert client.get("/v1/deals/" + before["id"], headers=auth(owner)).json() == before


def test_viewer_can_read_but_not_save_and_anonymous_denied(client):
    owner = register(client)
    viewer = register(client, "viewer")
    added = client.post(
        "/v1/organizations/" + owner["organization_id"] + "/members",
        headers=auth(owner),
        json={"email": "viewer@example.com", "role": "viewer"},
    )
    assert added.status_code == 201
    switched = client.post(
        "/v1/auth/switch-org",
        headers=auth(viewer),
        json={"organization_id": owner["organization_id"]},
    )
    assert switched.status_code == 200
    principal = switched.json()
    assert client.get("/v1/property-buy-box", headers=auth(principal)).status_code == 200
    assert save(client, principal).status_code == 403
    assert client.get("/v1/property-buy-box").status_code == 401


def test_uniqueness_failure_rolls_back_and_requires_reload(client, db):
    owner = register(client)
    with patch.object(
        type(db), "commit", side_effect=IntegrityError("synthetic", {}, Exception("synthetic"))
    ):
        result = save(client, owner)
    assert result.status_code == 409
    assert db.query(PropertyBuyBox).count() == 0


def test_normalized_criteria_and_response_preserve_zero():
    values = PropertyBuyBoxSave.model_validate(
        criteria(name="  Ohio  pilot ", state=" oh ", county="  Franklin  ", min_units=0)
    )
    assert (
        values.name == "Ohio pilot"
        and values.state == "OH"
        and values.county == "Franklin"
        and values.min_units == 0
    )


def test_public_demo_session_cannot_read_or_save_buy_box(client, monkeypatch):
    from app import config
    from app.services.demo_access import DEMO_ORG_ID, DEMO_USER_ID
    from app.services.security import create_access_token

    monkeypatch.setattr(config, "DEMO_ENABLED", True)
    token = create_access_token(user_id=DEMO_USER_ID, org_id=DEMO_ORG_ID, demo=True)
    headers = {"Authorization": "Bearer " + token}
    for path in (
        "/v1/property-buy-box",
        "/v1/property-buy-box/properties",
        "/v1/property-buy-box/export",
    ):
        assert client.get(path, headers=headers).status_code == 403
    assert client.put("/v1/property-buy-box", headers=headers, json=criteria()).status_code == 403
