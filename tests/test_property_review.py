"""Synthetic review state never changes facts or underwriting."""

from unittest.mock import patch

import pytest
from sqlalchemy.exc import IntegrityError

from app.models.buy_box import BuyBox
from app.models.deal import Deal
from app.models.deal_assumptions import DealAssumptions
from app.models.deal_outputs import DealOutputs
from app.models.property_evidence import PropertyEvidenceClaim
from app.models.property_review import PropertyReview
from tests.test_property_buy_box import auth, imported, register, row
from tests.test_property_buy_box import strict as strict  # noqa: F401


def queue(client, identity, query=""):
    response = client.get("/v1/property-review" + query, headers=auth(identity))
    assert response.status_code == 200, response.text
    return response.json()


def subject(client, identity):
    imported(client, identity, [row()])
    return queue(client, identity)["items"][0]["property"]["id"]


def save(client, identity, pid, **changes):
    return client.put(
        "/v1/property-review/" + pid,
        headers=auth(identity),
        json={"status": "saved", "expected_version": 0, **changes},
    )


def test_implicit_unreviewed_read_does_not_persist(client, db):
    owner = register(client)
    assert queue(client, owner)["items"] == []
    subject(client, owner)
    assert queue(client, owner)["items"][0]["review"] == {
        "status": "unreviewed",
        "version": 0,
        "note": None,
        "follow_up_date": None,
        "updated_at": None,
    }
    assert db.query(PropertyReview).count() == 0
    assert queue(client, owner, "?status=saved")["items"] == []


def test_transitions_reload_optimistic_versions_and_clear_date(client, db):
    owner = register(client)
    pid = subject(client, owner)
    first = save(client, owner, pid, note="  Research shortlist  ")
    assert first.status_code == 200, first.text
    review = first.json()["review"]
    assert review["version"] == 1 and review["note"] == "Research shortlist"
    assert review["updated_at"].endswith("Z")
    assert queue(client, owner)["items"][0]["review"] == review
    assert save(client, owner, pid).status_code == 409
    following = save(
        client,
        owner,
        pid,
        status="follow_up",
        expected_version=1,
        follow_up_date="2027-01-15",
        note="Check source document",
    )
    assert following.status_code == 200, following.text
    assert following.json()["review"]["follow_up_date"] == "2027-01-15"
    assert save(client, owner, pid, status="dismissed", expected_version=1).status_code == 409
    for version, status in [(2, "dismissed"), (3, "unreviewed"), (4, "saved")]:
        response = save(client, owner, pid, status=status, expected_version=version)
        assert response.status_code == 200, response.text
        result = response.json()["review"]
        assert result["version"] == version + 1 and result["status"] == status
        assert result["follow_up_date"] is None
    assert queue(client, owner, "?status=saved")["items"][0]["review"]["version"] == 5
    assert queue(client, owner, "?status=unreviewed")["items"] == []
    assert db.query(PropertyReview).count() == 1


@pytest.mark.parametrize(
    "changes",
    [
        {"status": "approved"},
        {"expected_version": True},
        {"expected_version": -1},
        {"expected_version": "0"},
        {"expected_version": 2147483647},
        {"note": "x" * 1001},
        {"note": "bad\x00note"},
        {"follow_up_date": "2027-01-01"},
        {"status": "follow_up", "follow_up_date": "2027-02-30"},
        {"status": "follow_up", "follow_up_date": "2027-01-01T00:00:00Z"},
        {"status": "follow_up", "follow_up_date": 1798761600},
        {"status": "follow_up", "follow_up_date": "20270101"},
        {"verified": True},
    ],
)
def test_invalid_save_is_rejected_without_rows(client, db, changes):
    owner = register(client)
    pid = subject(client, owner)
    response = save(client, owner, pid, **changes)
    assert response.status_code == 422, response.text
    assert response.headers["cache-control"] == "no-store"
    assert db.query(PropertyReview).count() == 0


def test_optional_date_and_past_due_are_date_only_not_automatic_state(client):
    owner = register(client)
    pid = subject(client, owner)
    response = save(client, owner, pid, status="follow_up")
    assert response.status_code == 200 and response.json()["review"]["follow_up_date"] is None
    response = save(
        client, owner, pid, status="follow_up", expected_version=1, follow_up_date="2000-01-01"
    )
    assert response.status_code == 200
    result = queue(client, owner, "?status=follow_up")["items"][0]["review"]
    assert result["status"] == "follow_up" and result["follow_up_date"] == "2000-01-01"


def test_filter_sort_and_bounded_pagination_include_implicit_and_reset(client):
    owner = register(client)
    imported(client, owner, [row(address=f"{number} Synthetic") for number in range(100, 104)])
    rows = queue(client, owner)["items"]
    ids = [item["property"]["id"] for item in rows]
    assert len(set(ids)) == 4
    assert (
        save(client, owner, ids[0], status="follow_up", follow_up_date="2027-02-01").status_code
        == 200
    )
    assert (
        save(client, owner, ids[1], status="follow_up", follow_up_date="2027-01-01").status_code
        == 200
    )
    assert save(client, owner, ids[2], status="unreviewed").status_code == 200
    result = queue(client, owner, "?status=follow_up&limit=1")
    assert result["items"][0]["property"]["id"] == ids[1]
    assert (
        result["has_more"]
        and result["next_offset"] == 1
        and result["offset"] == 0
        and result["limit"] == 1
    )
    second = queue(client, owner, "?status=follow_up&limit=1&offset=1")
    assert second["items"][0]["property"]["id"] == ids[0]
    assert not second["has_more"] and second["next_offset"] is None
    assert {
        item["property"]["id"] for item in queue(client, owner, "?status=unreviewed")["items"]
    } == {ids[2], ids[3]}
    for query in ["?status=unknown", "?limit=101", "?limit=0", "?offset=-1", "?offset=100001"]:
        assert client.get("/v1/property-review" + query, headers=auth(owner)).status_code == 422


def test_private_tenant_viewer_demo_and_anonymous_guards(client, monkeypatch):
    from app import config
    from app.services.demo_access import DEMO_ORG_ID, DEMO_USER_ID
    from app.services.security import create_access_token

    owner = register(client)
    foreign = register(client, "foreign")
    pid = subject(client, owner)
    assert queue(client, foreign)["items"] == []
    assert save(client, foreign, pid).status_code == 404
    assert save(client, owner, "unavailable-property").status_code == 404
    viewer = register(client, "viewer")
    response = client.post(
        f"/v1/organizations/{owner['organization_id']}/members",
        headers=auth(owner),
        json={"email": "viewer@example.com", "role": "viewer"},
    )
    assert response.status_code == 201
    switched = client.post(
        "/v1/auth/switch-org",
        headers=auth(viewer),
        json={"organization_id": owner["organization_id"]},
    )
    assert switched.status_code == 200
    assert len(queue(client, switched.json())["items"]) == 1
    assert save(client, switched.json(), pid).status_code == 403
    for response in [
        client.get("/v1/property-review"),
        client.put("/v1/property-review/" + pid, json={"status": "saved", "expected_version": 0}),
    ]:
        assert response.status_code == 401 and response.headers["cache-control"] == "no-store"
    monkeypatch.setattr(config, "DEMO_ENABLED", True)
    token = create_access_token(user_id=DEMO_USER_ID, org_id=DEMO_ORG_ID, demo=True)
    headers = {"Authorization": "Bearer " + token}
    assert client.get("/v1/property-review", headers=headers).status_code == 403
    assert (
        client.put(
            "/v1/property-review/" + pid,
            headers=headers,
            json={"status": "saved", "expected_version": 0},
        ).status_code
        == 403
    )


def test_decisions_preserve_import_evidence_buy_boxes_and_underwriting(client, db):
    owner = register(client)
    before_deal = client.post(
        "/v1/deals",
        headers=auth(owner),
        json={"name": "Synthetic existing deal", "asking_price": 950000},
    ).json()
    legacy = BuyBox(
        organization_id=owner["organization_id"], asset_type="multifamily", min_irr=0.15
    )
    db.add(legacy)
    db.commit()
    pid = subject(client, owner)
    before_property = client.get("/v1/property-intake", headers=auth(owner)).json()
    before_fit = client.get("/v1/property-buy-box/properties", headers=auth(owner)).json()
    before_evidence = client.get("/v1/property-evidence/" + pid, headers=auth(owner)).json()
    models = [Deal, DealAssumptions, DealOutputs, BuyBox, PropertyEvidenceClaim]
    counts = [db.query(model).count() for model in models]
    for version, status in enumerate(["saved", "dismissed", "follow_up", "unreviewed"]):
        assert save(client, owner, pid, status=status, expected_version=version).status_code == 200
    assert client.get("/v1/property-intake", headers=auth(owner)).json() == before_property
    assert client.get("/v1/property-buy-box/properties", headers=auth(owner)).json() == before_fit
    assert client.get("/v1/property-evidence/" + pid, headers=auth(owner)).json() == before_evidence
    assert client.get("/v1/deals/" + before_deal["id"], headers=auth(owner)).json() == before_deal
    assert [db.query(model).count() for model in models] == counts
    assert db.get(BuyBox, legacy.id).min_irr == 0.15


def test_uniqueness_failure_rolls_back_and_requires_reload(client, db):
    owner = register(client)
    pid = subject(client, owner)
    with patch.object(
        type(db), "commit", side_effect=IntegrityError("synthetic", {}, Exception("synthetic"))
    ):
        response = save(client, owner, pid)
    assert response.status_code == 409
    assert db.query(PropertyReview).count() == 0
