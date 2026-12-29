"""Decision capture on a separately provisioned, nonce-guarded local PostgreSQL DB."""

import importlib.util
import os
from concurrent.futures import ThreadPoolExecutor, wait
from pathlib import Path
from threading import Barrier, Event
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

from app.db import _set_rls_org, get_db
from app.main import app
from app.services.account_lockout import lockout
from app.services.rate_limiter import InMemoryRateLimiter, limiter
from app.utils.org_scope import RequestContext, reset_current_context, set_current_context
from tests.postgres_target_guard import validate_snapshot_test_target
from tests.test_property_review_postgres import PASSWORD, payload, property_row

URL = os.environ.get("SNAPSHOT_TEST_POSTGRES_URL")
RUN_ID = os.environ.get("SNAPSHOT_TEST_RUN_ID")
pytestmark = pytest.mark.skipif(not URL, reason="Owned local PostgreSQL snapshot target required")


def test_decision_history_restricted_postgres(monkeypatch):
    target = validate_snapshot_test_target(URL, RUN_ID, os.environ)
    engine = create_engine(
        target.url,
        poolclass=NullPool,
        hide_parameters=True,
        connect_args={
            "connect_timeout": 5,
            "options": "-c statement_timeout=10000 -c lock_timeout=5000",
        },
    )

    def verify(connection, _record):
        cursor = connection.cursor()
        try:
            cursor.execute("BEGIN READ ONLY")
            cursor.execute(
                "SELECT current_database(),current_user,session_user,rolsuper,rolbypassrls FROM pg_roles WHERE rolname=current_user"
            )
            assert cursor.fetchone() == (
                target.database,
                target.username,
                target.username,
                False,
                False,
            )
            cursor.execute(
                "SELECT shobj_description(oid,'pg_database') FROM pg_database WHERE datname=current_database()"
            )
            assert cursor.fetchone() == (target.marker,)
            cursor.execute(
                "SELECT relrowsecurity,relforcerowsecurity FROM pg_class WHERE oid='property_decision_events'::regclass"
            )
            assert cursor.fetchone() == (True, True)
        finally:
            connection.rollback()
            cursor.close()

    event.listen(engine, "connect", verify)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    event.listen(factory, "after_begin", _set_rls_org)
    previous = app.dependency_overrides.get(get_db)

    def override():
        with factory() as session:
            yield session

    def no_external(*_args, **_kwargs):
        pytest.fail("Synthetic decision acceptance must not fetch sources or models")

    monkeypatch.setattr("urllib.request.urlopen", no_external)
    monkeypatch.setattr("app.services.llm_client.get_default_llm_client", no_external)
    monkeypatch.setattr("app.middleware.auth_context.ALLOW_ANONYMOUS", False)
    assert isinstance(limiter, InMemoryRateLimiter)
    limiter.clear()
    lockout.clear()
    app.dependency_overrides[get_db] = override
    nonce = uuid4().hex
    try:
        with TestClient(app) as client:

            def request(method, path, identity=None, **kwargs):
                headers = (
                    {"Authorization": "Bearer " + identity["access_token"]} if identity else {}
                )
                return client.request(method, "/v1" + path, headers=headers, **kwargs)

            def register(label):
                email = f"decision-{label}-{nonce}@example.com"
                result = request(
                    "POST",
                    "/auth/register",
                    json={
                        "email": email,
                        "password": PASSWORD,
                        "full_name": "SYNTHETIC " + label,
                        "organization_name": "Synthetic decision " + label,
                    },
                )
                assert result.status_code == 201, result.text
                return result.json(), email

            owner, _ = register("owner")
            outsider, _ = register("outsider")
            viewer, viewer_email = register("viewer")
            files = {
                "file": (
                    "synthetic-decisions.csv",
                    payload(
                        property_row("SYNTHETIC decision one"),
                        property_row("SYNTHETIC decision two"),
                    ),
                    "text/csv",
                )
            }
            preview = request("POST", "/property-intake/preview", owner, files=files)
            assert preview.status_code == 200, preview.text
            imported = request(
                "POST",
                "/property-intake/commit",
                owner,
                files=files,
                data={"preview_fingerprint": preview.json()["preview_fingerprint"]},
            )
            assert imported.status_code == 200, imported.text
            properties = request("GET", "/property-intake", owner).json()["items"]
            pid = properties[0]["id"]
            path = f"/property-review/{pid}"

            def basis():
                response = request("GET", path + "/decision-basis", owner)
                assert response.status_code == 200, response.text
                return response.json()["basis_fingerprint"]

            def history():
                response = request("GET", path + "/history", owner)
                assert response.status_code == 200, response.text
                return response.json()["items"]

            def capture_data(version, token, key=None):
                return {
                    "status": "saved",
                    "expected_version": version,
                    "decision_capture": {
                        "idempotency_key": key or str(uuid4()),
                        "expected_basis_fingerprint": token,
                        "acquisition_decision": "monitor",
                        "rationale": "Synthetic qualified evidence review",
                        "investment_thesis": "Synthetic unvalidated hypothesis",
                        "reason_codes": ["evidence_gap"],
                    },
                }

            token = basis()
            concurrent = [capture_data(0, token), capture_data(0, token)]
            gate = Barrier(2)

            def save(body):
                gate.wait(timeout=10)
                return request("PUT", path, owner, json=body)

            with ThreadPoolExecutor(max_workers=2) as pool:
                results = list(pool.map(save, concurrent))
            assert sorted(r.status_code for r in results) == [200, 409], [r.text for r in results]
            assert len(history()) == 1 and history()[0]["review_version"] == 1
            first = history()[0]
            frozen_json = request("GET", path + f"/history/{first['id']}/export", owner)
            frozen_md = request(
                "GET", path + f"/history/{first['id']}/export?format=markdown", owner
            )
            assert frozen_json.status_code == frozen_md.status_code == 200

            shared = capture_data(1, basis())
            gate = Barrier(2)
            with ThreadPoolExecutor(max_workers=2) as pool:
                results = list(pool.map(save, [shared, shared]))
            assert [r.status_code for r in results] == [200, 200], [r.text for r in results]
            assert results[0].json() == results[1].json()
            assert len(history()) == 2

            stale = capture_data(2, basis())
            changed = request(
                "PUT",
                "/property-buy-box",
                owner,
                json={
                    "name": "New synthetic criteria",
                    "state": "OH",
                    "min_units": 50,
                    "expected_version": 0,
                },
            )
            assert changed.status_code == 200, changed.text
            assert request("PUT", path, owner, json=stale).status_code == 409
            stale = capture_data(2, basis())
            changed = request(
                "POST",
                f"/property-evidence/{pid}/claims",
                owner,
                json={"fact_key": "unit_count", "value": 30},
            )
            assert changed.status_code == 201, changed.text
            assert request("PUT", path, owner, json=stale).status_code == 409
            assert len(history()) == 2
            assert (
                request("GET", path + f"/history/{first['id']}/export", owner).content
                == frozen_json.content
            )
            assert (
                request(
                    "GET", path + f"/history/{first['id']}/export?format=markdown", owner
                ).content
                == frozen_md.content
            )
            assert (
                request("PUT", path, owner, json=shared).status_code == 200
            )  # stable replay after input changes

            assert (
                request(
                    "POST",
                    f"/organizations/{owner['organization_id']}/members",
                    owner,
                    json={"email": viewer_email, "role": "viewer"},
                ).status_code
                == 201
            )
            switched = request(
                "POST",
                "/auth/switch-org",
                viewer,
                json={"organization_id": owner["organization_id"]},
            )
            assert switched.status_code == 200
            assert request("GET", path + "/history", switched.json()).status_code == 200
            assert (
                request("PUT", path, switched.json(), json=capture_data(2, basis())).status_code
                == 403
            )
            assert request("GET", path + "/history", outsider).status_code == 404
            assert (
                request("GET", path + f"/history/{first['id']}/export", outsider).status_code == 404
            )

            # Pause after the old basis and review write but before event flush.
            # A criteria/evidence writer must wait for the same protected inputs.
            from app.services import property_decision_history as decision_service

            original_store = decision_service.store_event
            for phase in ("criteria", "evidence"):
                paused, release = Event(), Event()

                def paused_store(*args, **kwargs):
                    paused.set()
                    if not release.wait(timeout=10):
                        raise RuntimeError("Synthetic synchronization deadline")
                    return original_store(*args, **kwargs)

                current = history()[0]["review_version"]
                data = capture_data(current, basis())
                with monkeypatch.context() as local:
                    local.setattr(decision_service, "store_event", paused_store)
                    with ThreadPoolExecutor(max_workers=2) as pool:
                        decision_future = pool.submit(request, "PUT", path, owner, json=data)
                        try:
                            assert paused.wait(timeout=10)
                            if phase == "criteria":
                                write_future = pool.submit(
                                    request,
                                    "PUT",
                                    "/property-buy-box",
                                    owner,
                                    json={
                                        "name": "Concurrent criteria",
                                        "state": "OH",
                                        "min_units": 75,
                                        "expected_version": 1,
                                    },
                                )
                            else:
                                write_future = pool.submit(
                                    request,
                                    "POST",
                                    f"/property-evidence/{pid}/claims",
                                    owner,
                                    json={"fact_key": "unit_count", "value": 31},
                                )
                            done, _ = wait([write_future], timeout=0.2)
                            assert not done, "Input writer bypassed the held decision lock"
                        finally:
                            release.set()
                        decision_response, writer_response = (
                            decision_future.result(timeout=10),
                            write_future.result(timeout=10),
                        )
                        assert decision_response.status_code == 200, decision_response.text
                        assert writer_response.status_code == (
                            200 if phase == "criteria" else 201
                        ), writer_response.text
                latest = history()[0]
                frozen = request("GET", path + f"/history/{latest['id']}", owner).json()[
                    "snapshot"
                ]["basis_before_decision"]
                if phase == "criteria":
                    assert frozen["evidence"]["buy_box"]["version"] == 1
                    assert (
                        request("GET", "/property-buy-box", owner).json()["buy_box"]["version"] == 2
                    )
                else:
                    assert not any(claim["value"] == 31 for claim in frozen["evidence"]["claims"])
                    assert any(
                        claim["value"] == 31
                        for claim in request("GET", f"/property-evidence/{pid}", owner).json()[
                            "claims"
                        ]
                    )
            assert len(history()) == 4
            with monkeypatch.context() as local:

                def refuse_capture(*_args, **_kwargs):
                    raise RuntimeError("Synthetic rollback fault")

                local.setattr(decision_service, "store_event", refuse_capture)
                with pytest.raises(RuntimeError, match="Synthetic rollback fault"):
                    request("PUT", path, owner, json=capture_data(4, basis()))
            assert len(history()) == 4

            context = set_current_context(
                RequestContext(owner["organization_id"], owner["user_id"])
            )
            try:
                with factory() as session:
                    for sql in (
                        "UPDATE property_decision_events SET rationale=rationale WHERE property_id=:pid",
                        "DELETE FROM property_decision_events WHERE property_id=:pid",
                    ):
                        with pytest.raises(DBAPIError) as refused:
                            session.execute(text(sql), {"pid": pid})
                            session.commit()
                        assert "immutable" in str(refused.value.orig)
                        session.rollback()
                    # A FORCE-RLS migration owner without global visibility must
                    # refuse downgrade before any drop. This restricted role also
                    # cannot silently interpret another tenant slice as empty.
                    spec = importlib.util.spec_from_file_location(
                        "decision_migration",
                        Path(__file__).parents[1]
                        / "alembic/versions/20261229_0001_property_decision_history.py",
                    )
                    migration = importlib.util.module_from_spec(spec)
                    spec.loader.exec_module(migration)
                    from alembic.migration import MigrationContext
                    from alembic.operations import Operations

                    with Operations.context(MigrationContext.configure(session.connection())):
                        with pytest.raises((RuntimeError, DBAPIError)):
                            migration.downgrade()
                    session.rollback()
                    assert (
                        session.execute(
                            text(
                                "SELECT count(*) FROM property_decision_events WHERE property_id=:pid"
                            ),
                            {"pid": pid},
                        ).scalar_one()
                        == 4
                    )
            finally:
                reset_current_context(context)

            context = set_current_context(
                RequestContext(outsider["organization_id"], outsider["user_id"])
            )
            try:
                with factory() as session:
                    assert (
                        session.execute(
                            text("SELECT id FROM property_decision_events WHERE property_id=:pid"),
                            {"pid": pid},
                        ).first()
                        is None
                    )
                    assert (
                        session.execute(
                            text("DELETE FROM property_decision_events WHERE property_id=:pid"),
                            {"pid": pid},
                        ).rowcount
                        == 0
                    )
                    session.rollback()
            finally:
                reset_current_context(context)
    finally:
        if previous is None:
            app.dependency_overrides.pop(get_db, None)
        else:
            app.dependency_overrides[get_db] = previous
        engine.dispose()
        limiter.clear()
        lockout.clear()


def test_decision_guard_uses_owning_schema(monkeypatch):
    """A parent in a nonpublic owning schema must still protect its history."""
    import hashlib
    from datetime import datetime, timezone

    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    target = validate_snapshot_test_target(URL, RUN_ID, os.environ)
    engine = create_engine(
        target.url,
        poolclass=NullPool,
        hide_parameters=True,
        connect_args={
            "connect_timeout": 5,
            "options": "-c statement_timeout=10000 -c lock_timeout=5000",
        },
    )
    schema = "decision_guard_" + uuid4().hex
    org, pid, eid = str(uuid4()), str(uuid4()), str(uuid4())

    def guard(connection, _record):
        cursor = connection.cursor()
        try:
            cursor.execute("BEGIN READ ONLY")
            cursor.execute(
                "SELECT current_database(),current_user,session_user,rolsuper,rolbypassrls FROM pg_roles WHERE rolname=current_user"
            )
            assert cursor.fetchone() == (
                target.database,
                target.username,
                target.username,
                False,
                False,
            )
            cursor.execute(
                "SELECT shobj_description(oid,'pg_database') FROM pg_database WHERE datname=current_database()"
            )
            assert cursor.fetchone() == (target.marker,)
        finally:
            connection.rollback()
            cursor.close()

    event.listen(engine, "connect", guard)
    spec = importlib.util.spec_from_file_location(
        "history_schema_migration",
        Path(__file__).parents[1] / "alembic/versions/20261229_0001_property_decision_history.py",
    )
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    def scope(connection):
        connection.exec_driver_sql(f'SET LOCAL search_path="{schema}",public')
        connection.execute(text("SELECT set_config('app.current_org',:org,true)"), {"org": org})

    created = False
    try:
        with engine.begin() as connection:
            assert (
                connection.execute(
                    text("SELECT id FROM public.organizations WHERE id=:org"), {"org": org}
                ).first()
                is None
            )
            connection.exec_driver_sql(f'CREATE SCHEMA "{schema}"')
            created = True
            scope(connection)
            connection.exec_driver_sql("CREATE TABLE organizations (id varchar(36) PRIMARY KEY)")
            connection.exec_driver_sql(
                "CREATE TABLE property_intake_records (id varchar(36) PRIMARY KEY, organization_id varchar(36) REFERENCES organizations(id) ON DELETE CASCADE, UNIQUE(organization_id,id))"
            )
            with Operations.context(MigrationContext.configure(connection)):
                migration.upgrade()
            connection.execute(text("INSERT INTO organizations(id) VALUES (:org)"), {"org": org})
            connection.execute(
                text("INSERT INTO property_intake_records(id,organization_id) VALUES (:pid,:org)"),
                {"pid": pid, "org": org},
            )
            payload = dict(
                id=eid,
                organization_id=org,
                property_id=pid,
                actor_id=str(uuid4()),
                recorded_at=datetime.now(timezone.utc),
                review_version=1,
                review_status="saved",
                acquisition_decision=None,
                rationale=None,
                investment_thesis=None,
                reason_codes_json="[]",
                supersedes_event_id=None,
                idempotency_key="synthetic-schema-key",
                request_sha256="0" * 64,
                capture_basis="server_current_at_save",
                schema_version="property-decision-snapshot-v1",
                method="property-decision-v1",
                evidence_fingerprint="0" * 64,
                snapshot_sha256=hashlib.sha256(b"{}").hexdigest(),
                markdown_sha256=hashlib.sha256(b"SYNTHETIC").hexdigest(),
                snapshot_json="{}",
                snapshot_markdown="SYNTHETIC",
                review_json="{}",
            )
            connection.execute(
                text(
                    "INSERT INTO property_decision_events ("
                    + ",".join(payload)
                    + ") VALUES ("
                    + ",".join(":" + key for key in payload)
                    + ")"
                ),
                payload,
            )
        with engine.begin() as connection:
            scope(connection)
            for statement in (
                "DELETE FROM property_decision_events WHERE id=:id",
                "UPDATE property_decision_events SET rationale='rewrite' WHERE id=:id",
            ):
                with pytest.raises(DBAPIError) as refused:
                    with connection.begin_nested():
                        connection.execute(text(statement), {"id": eid})
                assert "immutable" in str(refused.value.orig)
            # Even with an unrelated tenant setting, a table-owning migration
            # must see the global nonempty table and retain it, restoring FORCE.
            connection.execute(text("SELECT set_config('app.current_org','not-this-tenant',true)"))
            with Operations.context(MigrationContext.configure(connection)):
                with pytest.raises(RuntimeError, match="nonempty"):
                    migration.downgrade()
            flags = connection.execute(
                text(
                    "SELECT relrowsecurity,relforcerowsecurity FROM pg_class WHERE oid='property_decision_events'::regclass"
                )
            ).one()
            assert tuple(flags) == (True, True)
            connection.execute(text("SELECT set_config('app.current_org',:org,true)"), {"org": org})
            assert (
                connection.execute(
                    text("SELECT count(*) FROM property_decision_events")
                ).scalar_one()
                == 1
            )
            connection.execute(text("DELETE FROM organizations WHERE id=:org"), {"org": org})
            assert (
                connection.execute(
                    text("SELECT count(*) FROM property_decision_events")
                ).scalar_one()
                == 0
            )
            with Operations.context(MigrationContext.configure(connection)):
                migration.downgrade()
            assert (
                connection.execute(
                    text("SELECT to_regclass('public.property_decision_events') IS NOT NULL")
                ).scalar_one()
                is True
            )
            assert (
                connection.execute(
                    text("SELECT to_regclass(:name)"),
                    {"name": schema + ".property_decision_events"},
                ).scalar_one()
                is None
            )
    finally:
        if created:
            with engine.begin() as connection:
                connection.exec_driver_sql(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
        engine.dispose()
