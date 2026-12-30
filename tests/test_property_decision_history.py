"""Private synthetic decision history never changes its frozen evidence basis."""

import hashlib
import json
from unittest.mock import patch
from uuid import uuid4

import pytest
from sqlalchemy import delete, text, update
from sqlalchemy.exc import IntegrityError

from app.models.property_decision import PropertyDecisionEvent
from app.models.property_intake import PropertyIntakeRecord
from app.models.property_review import PropertyReview
from tests.test_property_buy_box import strict as strict  # noqa: F401
from tests.test_property_review import auth, register, save, subject


@pytest.fixture(autouse=True)
def sqlite_foreign_keys(db):
    # The generic unit fixture creates its own engine. Exercise real cascades
    # and composite constraints as production app engines already do.
    db.execute(text("PRAGMA foreign_keys=ON"))
    assert db.execute(text("PRAGMA foreign_keys")).scalar_one() == 1


def basis(client, owner, pid):
    response = client.get(f"/v1/property-review/{pid}/decision-basis", headers=auth(owner))
    assert response.status_code == 200, response.text
    return response.json()


def capture(client, owner, pid, version=0, **changes):
    token = basis(client, owner, pid)["basis_fingerprint"]
    decision = {
        "idempotency_key": str(uuid4()),
        "expected_basis_fingerprint": token,
        "rationale": "Synthetic rationale",
        "investment_thesis": "Synthetic hypothesis",
        "reason_codes": ["evidence_gap"],
    }
    decision.update(changes.pop("decision_capture", {}))
    payload = {
        "status": "saved",
        "expected_version": version,
        "decision_capture": decision,
        **changes,
    }
    return client.put(f"/v1/property-review/{pid}", headers=auth(owner), json=payload), payload


def history(client, owner, pid):
    response = client.get(f"/v1/property-review/{pid}/history", headers=auth(owner))
    assert response.status_code == 200, response.text
    return response.json()


def exported(client, owner, pid, event_id, format="json"):
    response = client.get(
        f"/v1/property-review/{pid}/history/{event_id}/export?format={format}", headers=auth(owner)
    )
    assert response.status_code == 200, response.text
    return response


def test_legacy_response_unchanged_but_history_captures_server_basis(client, db):
    owner = register(client)
    pid = subject(client, owner)
    assert history(client, owner, pid)["items"] == []
    response = save(client, owner, pid, note="Legacy research shortlist")
    assert response.status_code == 200
    assert set(response.json()) == {"review"}
    assert set(response.json()["review"]) == {
        "status",
        "version",
        "note",
        "follow_up_date",
        "updated_at",
    }
    item = history(client, owner, pid)["items"][0]
    assert item["acquisition_decision"] is None
    assert item["capture_basis"] == "server_current_at_save"
    record = db.query(PropertyDecisionEvent).one()
    frozen = json.loads(record.snapshot_json)
    assert frozen["decision"]["rationale"] == "Legacy research shortlist"
    assert (
        frozen["basis_before_decision"]["evidence"]["read_contract"]
        == "transaction_locked_decision_capture"
    )
    assert frozen["basis_before_decision"]["review"]["version"] == 0
    assert frozen["review"]["version"] == 1


def test_explicit_decision_is_idempotent_after_current_state_changes(client, db):
    owner = register(client)
    pid = subject(client, owner)
    response, payload = capture(
        client, owner, pid, decision_capture={"acquisition_decision": "monitor"}
    )
    assert response.status_code == 200, response.text
    first = history(client, owner, pid)["items"][0]
    assert first["acquisition_decision"] == "monitor"
    assert first["capture_basis"] == "displayed_basis_confirmed"
    assert (
        client.post(
            f"/v1/property-evidence/{pid}/claims",
            headers=auth(owner),
            json={"fact_key": "unit_count", "value": 30},
        ).status_code
        == 201
    )
    assert save(client, owner, pid, status="dismissed", expected_version=1).status_code == 200
    repeated = client.put(f"/v1/property-review/{pid}", headers=auth(owner), json=payload)
    assert repeated.status_code == 200 and repeated.json() == response.json()
    assert db.query(PropertyDecisionEvent).count() == 2
    payload["decision_capture"]["rationale"] = "Different input under same key"
    assert (
        client.put(f"/v1/property-review/{pid}", headers=auth(owner), json=payload).status_code
        == 409
    )
    assert history(client, owner, pid)["items"][0]["review_version"] == 2


def test_historical_exports_stay_byte_identical_after_criteria_evidence_review_changes(client, db):
    owner = register(client)
    pid = subject(client, owner)
    response, _ = capture(client, owner, pid)
    assert response.status_code == 200
    item = history(client, owner, pid)["items"][0]
    before = {
        fmt: exported(client, owner, pid, item["id"], fmt).content for fmt in ("json", "markdown")
    }
    assert hashlib.sha256(before["json"]).hexdigest() == item["snapshot_sha256"]
    assert hashlib.sha256(before["markdown"]).hexdigest() == item["markdown_sha256"]
    assert (
        client.put(
            "/v1/property-buy-box",
            headers=auth(owner),
            json={"name": "Later criteria", "state": "OH", "min_units": 50, "expected_version": 0},
        ).status_code
        == 200
    )
    claim = client.post(
        f"/v1/property-evidence/{pid}/claims",
        headers=auth(owner),
        json={"fact_key": "unit_count", "value": 30},
    ).json()["claim"]
    assert (
        client.post(
            f"/v1/property-evidence/{pid}/claims/{claim['id']}/withdraw",
            headers=auth(owner),
            json={"reason": "Later correction"},
        ).status_code
        == 200
    )
    response, _ = capture(
        client,
        owner,
        pid,
        1,
        status="follow_up",
        follow_up_date="2027-01-01",
        decision_capture={"supersedes_event_id": item["id"], "acquisition_decision": "reject"},
    )
    assert response.status_code == 200
    assert history(client, owner, pid)["items"][0]["supersedes_event_id"] == item["id"]
    for fmt in before:
        assert exported(client, owner, pid, item["id"], fmt).content == before[fmt]
    snapshot = json.loads(before["json"])
    assert snapshot["basis_before_decision"]["evidence"]["buy_box"] is None
    assert snapshot["basis_before_decision"]["evidence"]["property"]["unit_count"] == 24
    assert db.query(PropertyReview).one().version == 2


@pytest.mark.parametrize("mutation", ["criteria", "evidence", "review"])
def test_stale_basis_never_writes_review_or_history(client, db, mutation):
    owner = register(client)
    pid = subject(client, owner)
    token = basis(client, owner, pid)["basis_fingerprint"]
    if mutation == "criteria":
        assert (
            client.put(
                "/v1/property-buy-box",
                headers=auth(owner),
                json={"name": "New box", "state": "OH", "expected_version": 0},
            ).status_code
            == 200
        )
    elif mutation == "evidence":
        assert (
            client.post(
                f"/v1/property-evidence/{pid}/claims",
                headers=auth(owner),
                json={"fact_key": "unit_count", "value": 0},
            ).status_code
            == 201
        )
    else:
        assert save(client, owner, pid).status_code == 200
    events = db.query(PropertyDecisionEvent).count()
    response = save(
        client,
        owner,
        pid,
        decision_capture={"idempotency_key": str(uuid4()), "expected_basis_fingerprint": token},
    )
    assert response.status_code == 409
    assert db.query(PropertyDecisionEvent).count() == events
    assert db.query(PropertyReview).count() == (1 if mutation == "review" else 0)


def test_event_failure_rolls_back_existing_and_new_review(client, db):
    owner = register(client)
    pid = subject(client, owner)
    with patch(
        "app.services.property_decision_history.store_event",
        side_effect=RuntimeError("Synthetic capture failure"),
    ):
        with pytest.raises(RuntimeError, match="Synthetic capture failure"):
            save(client, owner, pid)
    assert db.query(PropertyReview).count() == 0
    assert db.query(PropertyDecisionEvent).count() == 0
    assert save(client, owner, pid, note="Retain original").status_code == 200
    with patch(
        "app.services.property_decision_history.store_event",
        side_effect=RuntimeError("Synthetic capture failure"),
    ):
        with pytest.raises(RuntimeError):
            save(client, owner, pid, expected_version=1, note="Must roll back")
    db.expire_all()
    assert db.query(PropertyReview).one().version == 1
    assert db.query(PropertyReview).one().note == "Retain original"
    assert db.query(PropertyDecisionEvent).count() == 1


def test_database_and_orm_mutation_and_property_deletion_refused(client, db):
    owner = register(client)
    pid = subject(client, owner)
    assert save(client, owner, pid).status_code == 200
    item = db.query(PropertyDecisionEvent).one()
    for statement in [
        update(PropertyDecisionEvent).values(rationale="rewrite"),
        delete(PropertyDecisionEvent),
        delete(PropertyIntakeRecord).where(PropertyIntakeRecord.id == pid),
    ]:
        with pytest.raises(IntegrityError, match="immutable"):
            db.execute(statement)
        db.rollback()
    item.rationale = "rewrite"
    with pytest.raises(ValueError, match="immutable"):
        db.flush()
    db.rollback()
    assert history(client, owner, pid)["items"][0]["rationale"] is None


def test_legacy_export_erasure_preserved_with_history_and_corrections(client, db):
    owner = register(client)
    foreign = register(client, "foreign")
    pid = subject(client, owner)
    other_pid = subject(client, foreign)
    assert save(client, foreign, other_pid).status_code == 200
    response, _ = capture(client, owner, pid)
    assert response.status_code == 200
    first = history(client, owner, pid)["items"][0]
    response, _ = capture(
        client, owner, pid, 1, decision_capture={"supersedes_event_id": first["id"]}
    )
    assert response.status_code == 200
    exported_org = client.get(
        f"/v1/organizations/{owner['organization_id']}/export", headers=auth(owner)
    )
    assert exported_org.status_code == 200
    assert len(exported_org.json()["property_decision_events"]) == 2
    denied = client.post(
        f"/v1/organizations/{owner['organization_id']}/delete",
        headers=auth(owner),
        json={"confirm": "wrong"},
    )
    assert denied.status_code == 400
    assert len(history(client, owner, pid)["items"]) == 2
    erased = client.post(
        f"/v1/organizations/{owner['organization_id']}/delete",
        headers=auth(owner),
        json={"confirm": "Synthetic owner"},
    )
    assert erased.status_code == 200, erased.text
    assert erased.json()["rows_deleted"]["property_decision_events"] == 2
    assert (
        db.query(PropertyDecisionEvent).filter_by(organization_id=owner["organization_id"]).count()
        == 0
    )
    assert len(history(client, foreign, other_pid)["items"]) == 1


def test_history_guards_and_cross_property_correction(client):
    owner = register(client)
    foreign = register(client, "foreign")
    pid = subject(client, owner)
    other = subject(client, foreign)
    assert save(client, owner, pid).status_code == 200
    foreign_event = history(client, owner, pid)["items"][0]["id"]
    assert (
        client.get(f"/v1/property-review/{pid}/history", headers=auth(foreign)).status_code == 404
    )
    assert (
        client.get(
            f"/v1/property-review/{pid}/history/{foreign_event}", headers=auth(foreign)
        ).status_code
        == 404
    )
    response, _ = capture(
        client, foreign, other, decision_capture={"supersedes_event_id": foreign_event}
    )
    assert response.status_code == 404
    assert history(client, foreign, other)["items"] == []
    assert client.get(f"/v1/property-review/{pid}/history").status_code == 401
    assert (
        client.get(f"/v1/property-review/{pid}/history?limit=101", headers=auth(owner)).status_code
        == 422
    )


@pytest.mark.parametrize(
    "change",
    [
        {"idempotency_key": "short"},
        {"expected_basis_fingerprint": "bad"},
        {"acquisition_decision": "acquired"},
        {"reason_codes": ["unknown"]},
        {"reason_codes": ["pricing", "pricing"]},
        {"rationale": "x" * 2001},
        {"investment_thesis": "bad\x00text"},
        {"supersedes_event_id": "not-a-uuid"},
    ],
)
def test_invalid_explicit_capture_leaves_both_projections_empty(client, db, change):
    owner = register(client)
    pid = subject(client, owner)
    response, _ = capture(client, owner, pid, decision_capture=change)
    assert response.status_code == 422
    assert db.query(PropertyReview).count() == 0
    assert db.query(PropertyDecisionEvent).count() == 0


@pytest.mark.parametrize("same_request", [True, False])
def test_separate_connections_concurrent_submission_is_atomic(client, db, same_request):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from fastapi import HTTPException
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import NullPool

    from app.db import configure_sqlite_foreign_keys
    from app.schemas.property_review import PropertyReviewSave
    from app.services.property_review import save_review

    owner = register(client)
    pid = subject(client, owner)
    token = basis(client, owner, pid)["basis_fingerprint"]
    keys = [str(uuid4()), str(uuid4())]
    if same_request:
        keys[1] = keys[0]
    engine = create_engine(
        db.get_bind().url,
        connect_args={"check_same_thread": False, "timeout": 5},
        poolclass=NullPool,
    )
    configure_sqlite_foreign_keys(engine)
    Sessions = sessionmaker(bind=engine)
    barrier = Barrier(2)
    principal = {"org_id": owner["organization_id"], "user_id": owner["user_id"]}

    def worker(key):
        with Sessions() as session:
            payload = PropertyReviewSave(
                status="saved",
                expected_version=0,
                decision_capture={"idempotency_key": key, "expected_basis_fingerprint": token},
            )
            barrier.wait(timeout=5)
            try:
                result = save_review(session, principal, pid, payload)
                return 200, result.model_dump(mode="json")
            except HTTPException as error:
                return error.status_code, None

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(worker, keys))
        assert sorted(code for code, _ in results) == ([200, 200] if same_request else [200, 409])
        if same_request:
            assert results[0][1] == results[1][1]
        db.expire_all()
        assert db.query(PropertyReview).one().version == 1
        assert db.query(PropertyDecisionEvent).count() == 1
    finally:
        engine.dispose()


def test_size_failure_and_commit_failure_leave_no_orphan_event(client, db):
    owner = register(client)
    pid = subject(client, owner)
    with patch("app.services.property_decision_history.MAX_SNAPSHOT_BYTES", 10):
        assert save(client, owner, pid).status_code == 409
    assert db.query(PropertyDecisionEvent).count() == db.query(PropertyReview).count() == 0
    with patch.object(
        type(db), "commit", side_effect=IntegrityError("synthetic", {}, Exception("synthetic"))
    ):
        assert save(client, owner, pid).status_code == 409
    assert db.query(PropertyDecisionEvent).count() == db.query(PropertyReview).count() == 0


def test_viewer_reads_history_but_cannot_capture_and_demo_cannot_read(client, db, monkeypatch):
    from app import config
    from app.services.demo_access import DEMO_ORG_ID, DEMO_USER_ID
    from app.services.security import create_access_token

    owner = register(client)
    viewer = register(client, "viewer")
    pid = subject(client, owner)
    assert save(client, owner, pid).status_code == 200
    eid = history(client, owner, pid)["items"][0]["id"]
    assert (
        client.post(
            f"/v1/organizations/{owner['organization_id']}/members",
            headers=auth(owner),
            json={"email": "viewer@example.com", "role": "viewer"},
        ).status_code
        == 201
    )
    shared = client.post(
        "/v1/auth/switch-org",
        headers=auth(viewer),
        json={"organization_id": owner["organization_id"]},
    ).json()
    assert len(history(client, shared, pid)["items"]) == 1
    assert save(client, shared, pid, expected_version=1).status_code == 403
    assert db.query(PropertyDecisionEvent).count() == 1
    monkeypatch.setattr(config, "DEMO_ENABLED", True)
    headers = {
        "Authorization": "Bearer "
        + create_access_token(user_id=DEMO_USER_ID, org_id=DEMO_ORG_ID, demo=True)
    }
    for suffix in ["decision-basis", "history", f"history/{eid}", f"history/{eid}/export"]:
        assert client.get(f"/v1/property-review/{pid}/{suffix}", headers=headers).status_code == 403


def test_history_pagination_and_unknown_export_format(client):
    owner = register(client)
    pid = subject(client, owner)
    for n in range(3):
        assert save(client, owner, pid, expected_version=n).status_code == 200
    first = client.get(f"/v1/property-review/{pid}/history?limit=2", headers=auth(owner)).json()
    assert [row["review_version"] for row in first["items"]] == [3, 2]
    assert first["has_more"] and first["next_offset"] == 2
    tail = client.get(
        f"/v1/property-review/{pid}/history?limit=2&offset=2", headers=auth(owner)
    ).json()
    assert [row["review_version"] for row in tail["items"]] == [1] and not tail["has_more"]
    eid = first["items"][0]["id"]
    assert (
        client.get(
            f"/v1/property-review/{pid}/history/{eid}/export?format=html", headers=auth(owner)
        ).status_code
        == 422
    )


def test_client_cannot_reserve_future_legacy_request_keys(client, db):
    owner = register(client)
    pid = subject(client, owner)
    response, _ = capture(
        client, owner, pid, decision_capture={"idempotency_key": "legacy-version-2"}
    )
    assert response.status_code == 422
    assert db.query(PropertyDecisionEvent).count() == 0
    assert save(client, owner, pid).status_code == 200
    assert save(client, owner, pid, expected_version=1).status_code == 200
    assert db.query(PropertyDecisionEvent).count() == 2


def test_additive_migration_round_trip_and_nonempty_history_hold(client, db):
    import importlib.util
    from pathlib import Path

    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    owner = register(client)
    pid = subject(client, owner)
    # Simulate an existing projection from before capture existed. Do not invent
    # historical events when upgrading; the next actual write starts history.
    from datetime import datetime, timezone

    db.add(
        PropertyReview(
            organization_id=owner["organization_id"],
            property_id=pid,
            status="saved",
            version=7,
            note="Legacy before history",
            updated_at=datetime.now(timezone.utc),
        )
    )
    db.commit()
    spec = importlib.util.spec_from_file_location(
        "history_additive_migration",
        Path(__file__).parents[1] / "alembic/versions/20261229_0001_property_decision_history.py",
    )
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    with Operations.context(MigrationContext.configure(db.connection())):
        migration.downgrade()
        migration.upgrade()
    db.commit()
    assert db.query(PropertyReview).one().version == 7
    assert db.query(PropertyDecisionEvent).count() == 0
    assert (
        save(client, owner, pid, expected_version=7, note="New actual decision").status_code == 200
    )
    assert history(client, owner, pid)["items"][0]["review_version"] == 8
    with Operations.context(MigrationContext.configure(db.connection())):
        with pytest.raises(RuntimeError, match="nonempty"):
            migration.downgrade()
    db.rollback()
    assert db.query(PropertyDecisionEvent).count() == 1


def test_migration_and_model_guards_bind_actual_table_schema(monkeypatch):
    import importlib.util
    from pathlib import Path
    from types import SimpleNamespace

    from app.models.property_decision import immutable_database_guards

    statements = []
    connection = SimpleNamespace(
        dialect=SimpleNamespace(name="postgresql"),
        execute=lambda statement: statements.append(str(statement)),
    )
    immutable_database_guards(None, connection)
    model_guard = next(statement for statement in statements if "CREATE FUNCTION" in statement)
    assert "TG_TABLE_SCHEMA" in model_guard
    assert "%I.organizations" in model_guard
    assert "USING OLD.organization_id" in model_guard
    assert "public.organizations" not in model_guard
    assert "SECURITY DEFINER" not in model_guard
    spec = importlib.util.spec_from_file_location(
        "decision_schema_guard_migration",
        Path(__file__).parents[1] / "alembic/versions/20261229_0001_property_decision_history.py",
    )
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    migration_statements = []
    monkeypatch.setattr(migration.op, "get_bind", lambda: connection)
    monkeypatch.setattr(migration.op, "create_table", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(migration.op, "create_index", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(
        migration.op, "execute", lambda statement: migration_statements.append(str(statement))
    )
    migration.upgrade()
    migration_guard = next(
        statement for statement in migration_statements if "CREATE FUNCTION" in statement
    )
    assert migration_guard == model_guard
