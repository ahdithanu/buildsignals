"""Property review queue acceptance on an owned restricted PostgreSQL target.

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


def test_review_queue_concurrency_rls_and_unchanged_research(monkeypatch):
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
            for table in ("property_reviews", "property_intake_records"):
                cursor.execute(
                    "SELECT relrowsecurity,relforcerowsecurity FROM pg_class WHERE oid=%s::regclass",
                    (table,),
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
        pytest.fail("Review acceptance must not fetch external sources or models")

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
                email = f"review-{label}-{nonce}@example.com"
                response = request(
                    "POST",
                    "/auth/register",
                    json={
                        "email": email,
                        "password": PASSWORD,
                        "full_name": "Synthetic " + label,
                        "organization_name": "Synthetic review " + label,
                    },
                )
                assert response.status_code == 201, response.text
                return response.json(), email

            owner, _ = register("owner")
            outsider, _ = register("outsider")
            viewer, viewer_email = register("viewer")
            rows = [
                property_row("Synthetic Review One", unit_count="0"),
                property_row("Synthetic Review Two"),
            ]
            files = {"file": ("synthetic-review.csv", payload(*rows), "text/csv")}
            preview = request("POST", "/property-intake/preview", owner, files=files)
            assert preview.status_code == 200, preview.text
            commit = request(
                "POST",
                "/property-intake/commit",
                owner,
                files=files,
                data={"preview_fingerprint": preview.json()["preview_fingerprint"]},
            )
            assert commit.status_code == 200 and commit.json()["imported"] == 2, commit.text
            original_properties = request("GET", "/property-intake", owner).json()["items"]
            property_id = original_properties[0]["id"]
            path = f"/property-review/{property_id}"
            assert (
                request(
                    "PUT",
                    "/property-buy-box",
                    owner,
                    json={
                        "name": "Synthetic review criteria",
                        "state": "OH",
                        "min_units": 0,
                        "max_units": 300,
                        "expected_version": 0,
                    },
                ).status_code
                == 200
            )
            original_fit = request("GET", "/property-buy-box/properties", owner).json()
            original_evidence = request("GET", f"/property-evidence/{property_id}", owner).json()
            deal = request(
                "POST",
                "/deals",
                owner,
                json={
                    "name": "SYNTHETIC unchanged review deal",
                    "city": "Columbus",
                    "state": "OH",
                    "property_type": "multifamily",
                    "units": 24,
                    "asking_price": 1500000,
                },
            )
            assert deal.status_code == 201, deal.text
            original_deal = deal.json()
            legacy = request(
                "POST",
                "/buy-box",
                owner,
                json={
                    "asset_type": "multifamily",
                    "locations": "Columbus OH",
                    "min_price": 100000,
                    "max_price": 2000000,
                    "min_irr": 0.12,
                },
            )
            assert legacy.status_code == 201, legacy.text
            original_legacy = request("GET", "/buy-box", owner).json()
            initial = request("GET", "/property-review", owner)
            assert initial.status_code == 200, initial.text
            assert initial.headers["cache-control"] == "no-store"
            assert len(initial.json()["items"]) == 2
            assert all(
                item["review"]["status"] == "unreviewed" and item["review"]["version"] == 0
                for item in initial.json()["items"]
            )
            page = request("GET", "/property-review?limit=1", owner).json()
            assert len(page["items"]) == 1 and page["has_more"] is True and page["next_offset"] == 1
            next_page = request("GET", "/property-review?limit=1&offset=1", owner).json()
            assert len(next_page["items"]) == 1 and next_page["has_more"] is False
            assert page["items"][0]["property"]["id"] != next_page["items"][0]["property"]["id"]
            gate = Barrier(2)

            def create(number):
                gate.wait(timeout=10)
                return request(
                    "PUT",
                    path,
                    owner,
                    json={
                        "status": "saved",
                        "expected_version": 0,
                        "note": f"Synthetic save {number}",
                        "follow_up_date": None,
                    },
                )

            with ThreadPoolExecutor(max_workers=2) as workers:
                created = list(workers.map(create, range(2)))
            assert sorted(r.status_code for r in created) == [200, 409], [r.text for r in created]
            saved = request("GET", "/property-review?status=saved", owner).json()["items"]
            assert len(saved) == 1 and saved[0]["review"]["version"] == 1
            assert saved[0]["property"]["id"] == property_id
            gate = Barrier(2)

            def update(number):
                gate.wait(timeout=10)
                return request(
                    "PUT",
                    path,
                    owner,
                    json={
                        "status": "dismissed",
                        "expected_version": 1,
                        "note": f"Synthetic dismiss {number}",
                        "follow_up_date": None,
                    },
                )

            with ThreadPoolExecutor(max_workers=2) as workers:
                updated = list(workers.map(update, range(2)))
            assert sorted(r.status_code for r in updated) == [200, 409], [r.text for r in updated]
            dismissed = request("GET", "/property-review?status=dismissed", owner).json()["items"]
            assert len(dismissed) == 1 and dismissed[0]["review"]["version"] == 2
            assert (
                request(
                    "PUT",
                    path,
                    owner,
                    json={
                        "status": "follow_up",
                        "expected_version": 2,
                        "note": "Synthetic source recheck",
                        "follow_up_date": "2027-01-31",
                    },
                ).status_code
                == 200
            )
            follow = request("GET", "/property-review?status=follow_up", owner).json()["items"]
            assert len(follow) == 1 and follow[0]["review"]["follow_up_date"] == "2027-01-31"
            assert (
                request(
                    "PUT",
                    path,
                    owner,
                    json={
                        "status": "saved",
                        "expected_version": 3,
                        "note": None,
                        "follow_up_date": "2027-01-31",
                    },
                ).status_code
                == 422
            )
            assert (
                request(
                    "PUT",
                    path,
                    owner,
                    json={
                        "status": "unreviewed",
                        "expected_version": 3,
                        "note": None,
                        "follow_up_date": None,
                    },
                ).status_code
                == 200
            )
            reset = request("GET", "/property-review?status=unreviewed", owner).json()["items"]
            assert (
                len(reset) == 2
                and next(x for x in reset if x["property"]["id"] == property_id)["review"][
                    "version"
                ]
                == 4
            )
            assert request("GET", "/property-review", outsider).json()["items"] == []
            body = {"status": "saved", "expected_version": 0, "note": None, "follow_up_date": None}
            assert request("PUT", path, outsider, json=body).status_code == 404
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
            assert request("GET", "/property-review", shared_viewer).status_code == 200
            assert request("PUT", path, shared_viewer, json=body).status_code == 403
            assert request("GET", "/property-intake", owner).json()["items"] == original_properties
            assert request("GET", "/property-buy-box/properties", owner).json() == original_fit
            assert (
                request("GET", f"/property-evidence/{property_id}", owner).json()
                == original_evidence
            )
            assert request("GET", f"/deals/{original_deal['id']}", owner).json() == original_deal
            assert request("GET", "/buy-box", owner).json() == original_legacy
            context = set_current_context(
                RequestContext(outsider["organization_id"], outsider["user_id"])
            )
            try:
                with factory() as db:
                    assert (
                        db.execute(
                            text("SELECT id FROM property_reviews WHERE property_id=:id"),
                            {"id": property_id},
                        ).first()
                        is None
                    )
                    assert (
                        db.execute(
                            text("UPDATE property_reviews SET note=note WHERE property_id=:id"),
                            {"id": property_id},
                        ).rowcount
                        == 0
                    )
                    db.rollback()
                    from sqlalchemy.exc import IntegrityError

                    with pytest.raises(IntegrityError) as rejected:
                        db.execute(
                            text(
                                "INSERT INTO property_reviews (id,organization_id,property_id,status,version,updated_at) VALUES (:id,:org,:property,'saved',1,CURRENT_TIMESTAMP)"
                            ),
                            {
                                "id": str(uuid4()),
                                "org": outsider["organization_id"],
                                "property": property_id,
                            },
                        )
                        db.commit()
                    assert (
                        rejected.value.orig.diag.constraint_name
                        == "fk_property_review_tenant_property"
                    )
                    db.rollback()
            finally:
                reset_current_context(context)
            context = set_current_context(
                RequestContext(owner["organization_id"], owner["user_id"])
            )
            try:
                with factory() as db:
                    for assignment, constraint in [
                        ("status='invalid'", "ck_property_review_status"),
                        ("version=0", "ck_property_review_version"),
                        ("follow_up_date='2027-01-31'", "ck_property_review_follow_up"),
                    ]:
                        with pytest.raises(IntegrityError) as rejected:
                            db.execute(
                                text(
                                    f"UPDATE property_reviews SET {assignment} WHERE property_id=:id"
                                ),
                                {"id": property_id},
                            )
                            db.commit()
                        assert rejected.value.orig.diag.constraint_name == constraint
                        db.rollback()
                    from sqlalchemy.exc import DataError

                    with pytest.raises(DataError) as overlong_note:
                        db.execute(
                            text(
                                "UPDATE property_reviews SET note=repeat('x',1001) WHERE property_id=:id"
                            ),
                            {"id": property_id},
                        )
                        db.commit()
                    assert overlong_note.value.orig.pgcode == "22001"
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
