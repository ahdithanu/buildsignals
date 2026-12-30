"""Synthetic field evidence with retained provenance, not fact promotion."""

import csv
import io
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy.exc import IntegrityError

from app.models.deal import Deal
from app.models.deal_assumptions import DealAssumptions
from app.models.deal_outputs import DealOutputs
from app.models.property_evidence import PropertyEvidenceClaim
from app.services.account_lockout import lockout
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
            "password": "SyntheticEvidencePassword82!",
            "full_name": name,
            "organization_name": "Synthetic " + name,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def auth(identity):
    return {"Authorization": "Bearer " + identity["access_token"]}


def subject(client, identity, **values):
    row = {
        "address": "100 Synthetic Evidence Street",
        "city": "Columbus",
        "state": "OH",
        "unit_count": "24",
        "owner_of_record": "Synthetic Owner",
        "source_reference": "Synthetic CSV row reference",
        "checked_date": "2026-01-01",
        **values,
    }
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=list(row))
    writer.writeheader()
    writer.writerow(row)
    files = {"file": ("synthetic.csv", stream.getvalue().encode(), "text/csv")}
    preview = client.post("/v1/property-intake/preview", headers=auth(identity), files=files)
    assert preview.status_code == 200, preview.text
    committed = client.post(
        "/v1/property-intake/commit",
        headers=auth(identity),
        files=files,
        data={"preview_fingerprint": preview.json()["preview_fingerprint"]},
    )
    assert committed.status_code == 200, committed.text
    return client.get("/v1/property-intake", headers=auth(identity)).json()["items"][0]


def get_view(client, identity, property_id):
    result = client.get("/v1/property-evidence/" + property_id, headers=auth(identity))
    assert result.status_code == 200, result.text
    return result.json()


def claim(client, identity, property_id, **values):
    return client.post(
        f"/v1/property-evidence/{property_id}/claims",
        headers=auth(identity),
        json={
            "fact_key": "unit_count",
            "value": 30,
            "source_name": "Synthetic deed",
            "source_reference": "Synthetic document page2",
            "checked_date": "2026-01-02",
            **values,
        },
    )


def test_baseline_sources_missing_and_zero_are_not_inferred(client):
    identity = register(client)
    item = subject(client, identity, unit_count="0")
    result = get_view(client, identity, item["id"])
    facts = {row["fact_key"]: row for row in result["facts"]}
    assert (
        facts["unit_count"]["status"] == "recorded"
        and facts["unit_count"]["values"][0]["value"] == 0
    )
    assert facts["county"]["status"] == "missing"
    imported = [row for row in result["claims"] if row["origin"] == "csv_import"]
    assert imported and all(row["as_of_date"] is None for row in imported)
    assert all(row["source_reference"] == "Synthetic CSV row reference" for row in imported)
    assert all(
        row["property_match"] == "unconfirmed" and row["independently_verified"] is False
        for row in imported
    )
    assert all("imported_row_source_association" in row["warnings"] for row in imported)
    assert result["coverage"]["financing"]["status"] == "not_connected"
    assert result["coverage"]["development"]["status"] == "not_connected"
    assert result["read_contract"] == "sqlite_snapshot_read" and result["coverage_complete"] is True
    assert result["recheck_after_days"] == 90


def test_conflict_preserved_withdrawal_is_idempotent_and_does_not_promote(client, db):
    identity = register(client)
    item = subject(client, identity)
    saved = client.post(
        "/v1/deals", headers=auth(identity), json={"name": "Existing synthetic deal"}
    ).json()
    counts = [db.query(model).count() for model in (Deal, DealAssumptions, DealOutputs)]
    before = client.get("/v1/property-intake/" + item["id"], headers=auth(identity)).json()
    first = get_view(client, identity, item["id"])
    added = claim(client, identity, item["id"])
    assert added.status_code == 201, added.text
    cid = added.json()["claim"]["id"]
    duplicate = claim(client, identity, item["id"])
    assert duplicate.status_code == 200 and duplicate.json()["created"] is False
    assert duplicate.json()["claim"]["id"] == cid
    changed = get_view(client, identity, item["id"])
    units = next(row for row in changed["facts"] if row["fact_key"] == "unit_count")
    assert units["status"] == "conflict" and {row["value"] for row in units["values"]} == {24, 30}
    assert "apparent_difference_check_as_of_and_property_match" in units["warnings"]
    assert (
        client.get(
            f"/v1/property-evidence/{item['id']}/export",
            headers=auth(identity),
            params={"expected_fingerprint": first["snapshot_fingerprint"]},
        ).status_code
        == 409
    )
    exported = client.get(
        f"/v1/property-evidence/{item['id']}/export",
        headers=auth(identity),
        params={"expected_fingerprint": changed["snapshot_fingerprint"]},
    )
    assert exported.status_code == 200 and exported.json() == changed
    withdrawn = client.post(
        f"/v1/property-evidence/{item['id']}/claims/{cid}/withdraw",
        headers=auth(identity),
        json={"reason": "Wrong document association"},
    )
    assert withdrawn.status_code == 200 and withdrawn.json()["changed"] is True
    again = client.post(
        f"/v1/property-evidence/{item['id']}/claims/{cid}/withdraw",
        headers=auth(identity),
        json={"reason": "Later different reason"},
    )
    assert again.status_code == 200 and again.json()["changed"] is False
    assert again.json()["claim"] == withdrawn.json()["claim"]
    after = get_view(client, identity, item["id"])
    units = next(row for row in after["facts"] if row["fact_key"] == "unit_count")
    assert units["status"] == "recorded" and units["values"][0]["value"] == 24
    history = next(row for row in after["claims"] if row["id"] == cid)
    assert (
        history["value"] == 30
        and history["source_reference"] == "Synthetic document page2"
        and history["withdrawal_reason"] == "Wrong document association"
    )
    readded = claim(client, identity, item["id"])
    assert readded.status_code == 200 and readded.json()["claim"]["withdrawn_at"] is not None
    assert client.get("/v1/property-intake/" + item["id"], headers=auth(identity)).json() == before
    assert client.get("/v1/deals/" + saved["id"], headers=auth(identity)).json() == saved
    assert [db.query(model).count() for model in (Deal, DealAssumptions, DealOutputs)] == counts


def test_equal_values_group_sources_unsourced_present_and_recheck_policy(client):
    identity = register(client)
    item = subject(client, identity, source_reference="", checked_date="")
    before = get_view(client, identity, item["id"])
    owner = next(row for row in before["facts"] if row["fact_key"] == "owner_of_record")
    assert owner["status"] == "recorded" and "missing_reference" in owner["warnings"]
    assert "missing_checked_date" in owner["warnings"]
    today = datetime.now(timezone.utc).date()
    exact = (today - timedelta(days=90)).isoformat()
    old = (today - timedelta(days=91)).isoformat()
    first = claim(
        client,
        identity,
        item["id"],
        value=24,
        checked_date=exact,
        property_match="analyst_asserted",
    )
    assert first.status_code == 201 and "recheck_due" not in first.json()["claim"]["warnings"]
    second = claim(client, identity, item["id"], value=24, checked_date=old)
    assert second.status_code == 201 and "recheck_due" in second.json()["claim"]["warnings"]
    viewed = get_view(client, identity, item["id"])
    units = next(row for row in viewed["facts"] if row["fact_key"] == "unit_count")
    assert (
        units["status"] == "recorded"
        and len(units["values"]) == 1
        and len(units["values"][0]["claim_ids"]) == 3
    )
    assert first.json()["claim"]["independently_verified"] is False
    assert second.json()["claim"]["id"] in viewed["summary"]["recheck_due_claim_ids"]


@pytest.mark.parametrize(
    "changes",
    [
        {"fact_key": "loan_maturity_date", "value": "2027-01-01"},
        {"fact_key": "unit_count", "value": True},
        {"value": "30"},
        {"value": 1.5},
        {"value": -1},
        {"value": 1000001},
        {"fact_key": "state", "value": "XX"},
        {"fact_key": "owner_of_record", "value": 5},
        {"checked_date": "2026-01-01T00:00:00Z"},
        {"as_of_date": "9999-01-01"},
        {"property_match": "verified"},
        {"independently_verified": True},
        {"note": "\x00"},
    ],
)
def test_invalid_or_verification_claims_rejected(client, changes):
    identity = register(client)
    item = subject(client, identity)
    response = claim(client, identity, item["id"], **changes)
    assert response.status_code == 422, response.text


def test_roles_tenants_export_binding_and_withdrawal_reason(client):
    owner = register(client)
    item = subject(client, owner)
    added = claim(client, owner, item["id"])
    cid = added.json()["claim"]["id"]
    snap = get_view(client, owner, item["id"])
    foreign = register(client, "foreign")
    for path in (
        f"/v1/property-evidence/{item['id']}",
        f"/v1/property-evidence/{item['id']}/export?expected_fingerprint={snap['snapshot_fingerprint']}",
    ):
        assert client.get(path, headers=auth(foreign)).status_code == 404
    assert claim(client, foreign, item["id"]).status_code == 404
    assert (
        client.post(
            f"/v1/property-evidence/{item['id']}/claims/{cid}/withdraw",
            headers=auth(foreign),
            json={"reason": "Foreign"},
        ).status_code
        == 404
    )
    viewer = register(client, "viewer")
    assert (
        client.post(
            f"/v1/organizations/{owner['organization_id']}/members",
            headers=auth(owner),
            json={"email": "viewer@example.com", "role": "viewer"},
        ).status_code
        == 201
    )
    switched = client.post(
        "/v1/auth/switch-org",
        headers=auth(viewer),
        json={"organization_id": owner["organization_id"]},
    ).json()
    assert (
        client.get("/v1/property-evidence/" + item["id"], headers=auth(switched)).status_code == 200
    )
    assert claim(client, switched, item["id"]).status_code == 403
    assert (
        client.post(
            f"/v1/property-evidence/{item['id']}/claims/{cid}/withdraw",
            headers=auth(switched),
            json={"reason": "Viewer"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/v1/property-evidence/{item['id']}/claims/{cid}/withdraw",
            headers=auth(owner),
            json={"reason": " "},
        ).status_code
        == 422
    )
    assert (
        client.get(f"/v1/property-evidence/{item['id']}/export", headers=auth(owner)).status_code
        == 422
    )
    assert client.get("/v1/property-evidence/" + item["id"]).status_code == 401


def test_buybox_change_invalidates_export_without_promoting_evidence(client):
    identity = register(client)
    item = subject(client, identity)
    before = get_view(client, identity, item["id"])
    saved = client.put(
        "/v1/property-buy-box",
        headers=auth(identity),
        json={
            "name": "Synthetic box",
            "state": "OH",
            "min_units": 20,
            "max_units": 100,
            "expected_version": 0,
        },
    )
    assert saved.status_code == 200
    after = get_view(client, identity, item["id"])
    assert after["recorded_fit"]["status"] == "fit"
    assert before["snapshot_fingerprint"] != after["snapshot_fingerprint"]
    assert (
        client.get(
            f"/v1/property-evidence/{item['id']}/export",
            headers=auth(identity),
            params={"expected_fingerprint": before["snapshot_fingerprint"]},
        ).status_code
        == 409
    )
    assert claim(client, identity, item["id"], value=1).status_code == 201
    conflicted = get_view(client, identity, item["id"])
    assert conflicted["recorded_fit"] == after["recorded_fit"]
    assert conflicted["property"] == after["property"] and conflicted["buy_box"] == after["buy_box"]


def test_cap_and_defensive_incompleteness_do_not_hide_missing_claims(client, db):
    identity = register(client)
    item = subject(client, identity)

    def stored(number):
        return PropertyEvidenceClaim(
            organization_id=identity["organization_id"],
            property_id=item["id"],
            fact_key="unit_count",
            value=24,
            property_match="unconfirmed",
            content_sha256=str(number).zfill(64),
            created_by=identity["user_id"],
        )

    db.add_all([stored(n) for n in range(200)])
    db.commit()
    assert claim(client, identity, item["id"], value=25).status_code == 409
    assert db.query(PropertyEvidenceClaim).count() == 200
    db.add(stored(200))
    db.commit()
    snapshot = get_view(client, identity, item["id"])
    assert snapshot["coverage_complete"] is False and snapshot["summary"]["missing_fact_keys"] == []
    assert all(row["status"] == "incomplete" for row in snapshot["facts"])
    assert all("evidence_truncated" in row["warnings"] for row in snapshot["facts"])


@pytest.mark.parametrize("reason", [None, "   "])
def test_database_rejects_withdrawal_without_reason(client, db, reason):
    identity = register(client)
    item = subject(client, identity)
    created = claim(client, identity, item["id"]).json()["claim"]
    record = db.get(PropertyEvidenceClaim, created["id"])
    record.withdrawn_at = datetime.now(timezone.utc)
    record.withdrawal_reason = reason
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()
    assert db.get(PropertyEvidenceClaim, created["id"]).withdrawn_at is None


def test_connection_bound_session_fails_closed_without_engine_fallback(client, db):
    from fastapi import HTTPException
    from sqlalchemy.orm import Session

    from app.services.property_evidence import evidence_read_session

    connection = db.connection()
    with Session(bind=connection) as bound, pytest.raises(HTTPException) as error:
        with evidence_read_session(bound, "synthetic-org"):
            pytest.fail("Connection-local security settings must not be silently discarded")
    assert error.value.status_code == 503


@pytest.mark.parametrize("difference", [0, 1, 2, 3, 4])
def test_pg_read_role_database_and_namespace_mismatch_refuses_before_data(difference):
    from types import SimpleNamespace

    from fastapi import HTTPException

    from app.services.property_evidence import IDENTITY_SQL, evidence_read_session

    identity = ["app-role", "session-role", "owned-db", "public", ["pg_catalog", "public"]]
    changed = list(identity)
    changed[difference] = "different" if difference != 4 else ["pg_catalog", "other"]
    flags = {"rollback": False, "configured": False, "begun": False}

    class Result:
        def __init__(self, value):
            self.value = value

        def one(self):
            return self.value

    class Read:
        dialect = SimpleNamespace(name="postgresql")

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def execution_options(self, **options):
            assert options == {"isolation_level": "REPEATABLE READ", "postgresql_readonly": True}
            flags["configured"] = True
            return self

        def begin(self):
            flags["begun"] = True

        def exec_driver_sql(self, statement):
            assert statement == IDENTITY_SQL and flags["configured"] and flags["begun"]
            return Result(changed)

        def execute(self, *args):
            pytest.fail("No tenant configuration or business data after mismatched context")

        def rollback(self):
            flags["rollback"] = True

    engine = SimpleNamespace(dialect=SimpleNamespace(name="postgresql"), connect=lambda: Read())
    authenticated = SimpleNamespace(exec_driver_sql=lambda statement: Result(identity))
    db = SimpleNamespace(
        new=(),
        dirty=(),
        deleted=(),
        get_bind=lambda: engine,
        connection=lambda: authenticated,
        rollback=lambda: None,
    )
    with pytest.raises(HTTPException) as error:
        with evidence_read_session(db, "synthetic-org"):
            pytest.fail("Mismatched read context reached business projection")
    assert error.value.status_code == 503 and flags["rollback"]


def test_snapshot_releases_auth_checkout_before_using_single_slot_pool(tmp_path):
    from sqlalchemy import create_engine, event, text
    from sqlalchemy.orm import Session

    from app.services.property_evidence import evidence_read_session

    engine = create_engine(
        f"sqlite:///{tmp_path / 'one-slot.db'}", pool_size=1, max_overflow=0, pool_timeout=0.05
    )
    state = {"active": 0, "maximum": 0}

    @event.listens_for(engine, "checkout")
    def checkout(*args):
        state["active"] += 1
        state["maximum"] = max(state["maximum"], state["active"])

    @event.listens_for(engine, "checkin")
    def checkin(*args):
        state["active"] -= 1

    try:
        with Session(engine) as authenticated:
            assert authenticated.execute(text("SELECT 1")).scalar_one() == 1
            assert state["active"] == 1
            with evidence_read_session(authenticated, "synthetic-org") as (snapshot, contract):
                assert contract == "sqlite_snapshot_read"
                assert snapshot.execute(text("SELECT 1")).scalar_one() == 1
                assert state["active"] == 1
            assert state["active"] == 0
        assert state["maximum"] == 1
    finally:
        engine.dispose()


@pytest.mark.parametrize("pending_kind", ["new", "dirty", "deleted"])
def test_snapshot_refuses_pending_orm_changes_without_losing_them(client, db, pending_kind):
    from uuid import uuid4

    from fastapi import HTTPException

    from app.models.organization import Organization
    from app.services.property_evidence import evidence_read_session

    existing = Organization(id=str(uuid4()), name="Synthetic original", slug=uuid4().hex)
    db.add(existing)
    db.commit()
    if pending_kind == "new":
        pending = Organization(id=str(uuid4()), name="Unsaved synthetic", slug=uuid4().hex)
        db.add(pending)
    elif pending_kind == "dirty":
        pending = existing
        pending.name = "Unsaved edit"
    else:
        pending = existing
        db.delete(pending)
    with pytest.raises(HTTPException) as error:
        with evidence_read_session(db, "synthetic-org"):
            pytest.fail("Pending writes must not enter a read snapshot")
    assert error.value.status_code == 503
    assert pending in getattr(db, pending_kind)
    if pending_kind == "dirty":
        assert pending.name == "Unsaved edit"
    db.rollback()
