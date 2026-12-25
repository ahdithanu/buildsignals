"""Synthetic property CSV acceptance on an owned restricted PostgreSQL target.

The URL/UUID/physical marker guard is mandatory on every connection. Provision
and migrate a disposable local target independently; never point this at an
existing customer database. The test does not create schema or fetch sources.
"""

from __future__ import annotations

import csv
import io
import os
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

from app.db import _set_rls_org, get_db
from app.main import app
from app.services.account_lockout import lockout
from app.services.rate_limiter import InMemoryRateLimiter, limiter
from app.utils.org_scope import RequestContext, reset_current_context, set_current_context
from tests.postgres_target_guard import validate_snapshot_test_target

URL = os.environ.get("SNAPSHOT_TEST_POSTGRES_URL")
RUN_ID = os.environ.get("SNAPSHOT_TEST_RUN_ID")
pytestmark = pytest.mark.skipif(not URL, reason="Owned local PostgreSQL snapshot target required")
FIELDS = [
    "address",
    "city",
    "state",
    "zip_code",
    "county",
    "parcel_id",
    "unit_count",
    "owner_of_record",
    "source_name",
    "source_record_id",
    "source_reference",
    "checked_date",
]
PASSWORD = "SyntheticPropertyPassword82!"


def payload(*rows):
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=FIELDS)
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue().encode("utf-8-sig")


def property_row(address, **changes):
    return {
        "address": address,
        "city": "Columbus",
        "state": "OH",
        "zip_code": "43215",
        "county": "Franklin",
        "parcel_id": "",
        "unit_count": "24",
        "owner_of_record": "Synthetic Owner LLC",
        "source_name": "Customer research",
        "source_record_id": address,
        "source_reference": "Synthetic document, page 2",
        "checked_date": "2026-12-25",
        **changes,
    }


def test_csv_preview_commit_dedup_sources_rls_and_underwriting_unchanged(monkeypatch):
    target = validate_snapshot_test_target(URL, RUN_ID, os.environ)
    engine = create_engine(
        target.url,
        poolclass=NullPool,
        echo=False,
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
                "SELECT current_database(), current_user, session_user, rolsuper, rolbypassrls FROM pg_roles WHERE rolname=current_user"
            )
            assert cursor.fetchone() == (
                target.database,
                target.username,
                target.username,
                False,
                False,
            )
            cursor.execute(
                "SELECT shobj_description(oid, 'pg_database') FROM pg_database WHERE datname=current_database()"
            )
            assert cursor.fetchone() == (target.marker,)
            cursor.execute(
                "SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE oid='property_intake_records'::regclass"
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
        with factory() as db:
            yield db

    def no_external(*_args, **_kwargs):
        pytest.fail("Property intake tests must not request external sources or models")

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
                    {"Authorization": f"Bearer {identity['access_token']}"} if identity else {}
                )
                return client.request(method, "/v1" + path, headers=headers, **kwargs)

            def register(label):
                email = f"{label}-{nonce}@example.com"
                response = request(
                    "POST",
                    "/auth/register",
                    json={
                        "email": email,
                        "password": PASSWORD,
                        "full_name": "Synthetic " + label,
                        "organization_name": "Synthetic property intake " + label,
                    },
                )
                assert response.status_code == 201, response.text
                return response.json(), email

            def preview(content, identity):
                result = request(
                    "POST",
                    "/property-intake/preview",
                    identity,
                    files={"file": ("synthetic.csv", content, "text/csv")},
                )
                assert result.status_code == 200, result.text
                return result.json()

            def commit(content, fingerprint, identity):
                return request(
                    "POST",
                    "/property-intake/commit",
                    identity,
                    files={"file": ("synthetic.csv", content, "text/csv")},
                    data={"preview_fingerprint": fingerprint},
                )

            owner, _ = register("owner")
            outsider, _ = register("outsider")
            viewer, viewer_email = register("viewer")
            saved = request(
                "POST",
                "/deals",
                owner,
                json={
                    "name": "SYNTHETIC unchanged underwriting",
                    "city": "Columbus",
                    "state": "OH",
                    "property_type": "multifamily",
                    "units": 24,
                },
            )
            assert saved.status_code == 201, saved.text
            original = saved.json()
            before_deals = request("GET", "/deals", owner).json()
            assert request("GET", "/property-intake", owner).json()["items"] == []
            first = property_row("10 Synthetic Parcel Street")
            first_csv = payload(first)
            initial = preview(first_csv, owner)
            assert initial["summary"] == {"new": 1, "duplicate": 0, "conflict": 0, "invalid": 0}
            assert request("GET", "/property-intake", owner).json()["items"] == []
            imported = commit(first_csv, initial["preview_fingerprint"], owner)
            assert imported.status_code == 200 and imported.json()["imported"] == 1, imported.text
            second = property_row("20 Synthetic Parcel Street")
            mixed_csv = payload(
                second,
                second,
                property_row("30 Synthetic Parcel Street", unit_count="twenty"),
                {**first, "owner_of_record": "Conflicting asserted owner"},
            )
            mixed = preview(mixed_csv, owner)
            assert mixed["summary"] == {"new": 1, "duplicate": 1, "conflict": 1, "invalid": 1}
            assert [row["row_number"] for row in mixed["rows"]] == [2, 3, 4, 5]
            assert all(
                row["messages"] for row in mixed["rows"] if row["status"] in {"invalid", "conflict"}
            )
            assert len(request("GET", "/property-intake", owner).json()["items"]) == 1
            imported = commit(mixed_csv, mixed["preview_fingerprint"], owner)
            assert imported.status_code == 200 and imported.json()["imported"] == 1, imported.text
            items = request("GET", "/property-intake", owner).json()["items"]
            assert len(items) == 2
            by_address = {item["address"]: item for item in items}
            for item in items:
                assert item["source_reference"] == "Synthetic document, page 2"
                assert item["checked_date"] == "2026-12-25"
                assert (
                    item["evidence_status"] == "unreviewed"
                    and item["independently_verified"] is False
                )
            assert by_address[first["address"]]["owner_of_record"] == first["owner_of_record"]
            repeated = preview(mixed_csv, owner)
            assert repeated["summary"] == {"new": 0, "duplicate": 2, "conflict": 1, "invalid": 1}
            committed_again = commit(mixed_csv, repeated["preview_fingerprint"], owner)
            assert committed_again.status_code == 200 and committed_again.json()["imported"] == 0
            assert commit(mixed_csv, mixed["preview_fingerprint"], owner).status_code == 409
            assert len(request("GET", "/property-intake", owner).json()["items"]) == 2
            exported = request("GET", "/property-intake/export", owner)
            assert exported.status_code == 200 and "Synthetic document, page 2" in exported.text
            assert len(list(csv.DictReader(io.StringIO(exported.text.lstrip("\ufeff"))))) == 2
            assert request("GET", "/deals", owner).json() == before_deals
            unchanged = request("GET", f"/deals/{original['id']}", owner).json()
            assert unchanged["assumptions"] == original["assumptions"]
            assert unchanged["outputs"] == original["outputs"]
            assert request("GET", "/property-intake", outsider).json()["items"] == []
            assert commit(mixed_csv, repeated["preview_fingerprint"], outsider).status_code == 409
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
            shared_viewer = switched.json()
            viewer_preview = preview(mixed_csv, shared_viewer)
            assert (
                commit(mixed_csv, viewer_preview["preview_fingerprint"], shared_viewer).status_code
                == 403
            )
            # Two separately handled HTTP commits cannot create duplicate rows.
            concurrent_csv = payload(property_row("40 Synthetic Concurrent Street"))
            concurrent_preview = preview(concurrent_csv, owner)
            gate = Barrier(2)

            def concurrent_commit():
                gate.wait(timeout=10)
                return commit(concurrent_csv, concurrent_preview["preview_fingerprint"], owner)

            with ThreadPoolExecutor(max_workers=2) as workers:
                responses = list(workers.map(lambda _: concurrent_commit(), range(2)))
            assert sorted(response.status_code for response in responses) == [200, 409]
            assert len(request("GET", "/property-intake", owner).json()["items"]) == 3
            context = set_current_context(
                RequestContext(outsider["organization_id"], outsider["user_id"])
            )
            try:
                with factory() as db:
                    assert (
                        db.execute(
                            text("SELECT id FROM property_intake_records WHERE id=:id"),
                            {"id": by_address[first["address"]]["id"]},
                        ).first()
                        is None
                    )
                    assert (
                        db.execute(
                            text("UPDATE property_intake_records SET address=address WHERE id=:id"),
                            {"id": by_address[first["address"]]["id"]},
                        ).rowcount
                        == 0
                    )
                    db.rollback()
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
