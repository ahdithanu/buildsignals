"""Saved research-property buy-box acceptance on an owned restricted PostgreSQL target.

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


def test_saved_property_buy_box_fit_cas_rls_and_underwriting_unchanged(monkeypatch):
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
                "SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE oid='property_buy_boxes'::regclass"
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
        pytest.fail("Property buy-box tests must not request external sources or models")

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
                        "organization_name": "Synthetic property buy box " + label,
                    },
                )
                assert response.status_code == 201, response.text
                return response.json(), email

            owner, _ = register("owner")
            outsider, _ = register("outsider")
            viewer, viewer_email = register("viewer")
            assert request("GET", "/property-buy-box", owner).json() == {"buy_box": None}
            deal = request(
                "POST",
                "/deals",
                owner,
                json={
                    "name": "SYNTHETIC unchanged underwriting",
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
                    "notes": "Synthetic existing underwriting criteria",
                },
            )
            assert legacy.status_code == 201, legacy.text
            original_legacy = request("GET", "/buy-box", owner).json()
            fixtures = [
                property_row("20 Synthetic Units Street", unit_count="20"),
                property_row("100 Synthetic Units Street", unit_count="100"),
                property_row("19 Synthetic Units Street", unit_count="19"),
                property_row("101 Synthetic Units Street", unit_count="101"),
                property_row("Missing Units Synthetic Street", unit_count=""),
                property_row("Missing County Synthetic Street", county=""),
                property_row(
                    "Tennessee Synthetic Street", state="TN", city="Nashville", unit_count=""
                ),
                property_row("Zero Units Synthetic Street", unit_count="0"),
            ]
            csv_content = payload(*fixtures)
            files = {"file": ("synthetic-fit-properties.csv", csv_content, "text/csv")}
            preview = request("POST", "/property-intake/preview", owner, files=files)
            assert preview.status_code == 200, preview.text
            assert preview.json()["summary"]["new"] == len(fixtures)
            committed = request(
                "POST",
                "/property-intake/commit",
                owner,
                files=files,
                data={"preview_fingerprint": preview.json()["preview_fingerprint"]},
            )
            assert committed.status_code == 200 and committed.json()["imported"] == len(fixtures), (
                committed.text
            )
            unconfigured = request("GET", "/property-buy-box/properties", owner).json()
            assert unconfigured["buy_box"] is None
            assert len(unconfigured["items"]) == len(fixtures)
            assert {item["fit"]["status"] for item in unconfigured["items"]} == {"not_configured"}
            criteria = {
                "name": "Synthetic Ohio multifamily",
                "state": "OH",
                "county": "Franklin",
                "min_units": 20,
                "max_units": 100,
                "expected_version": 0,
            }
            first = request("PUT", "/property-buy-box", owner, json=criteria)
            assert first.status_code == 200, first.text
            box = first.json()["buy_box"]
            assert box["version"] == 1
            fitted = request("GET", "/property-buy-box/properties", owner)
            assert fitted.status_code == 200 and fitted.headers["cache-control"] == "no-store"
            result = fitted.json()
            statuses = {
                item["property"]["address"]: item["fit"]["status"] for item in result["items"]
            }
            assert statuses == {
                "20 Synthetic Units Street": "fit",
                "100 Synthetic Units Street": "fit",
                "19 Synthetic Units Street": "excluded",
                "101 Synthetic Units Street": "excluded",
                "Missing Units Synthetic Street": "unknown",
                "Missing County Synthetic Street": "unknown",
                "Tennessee Synthetic Street": "excluded",
                "Zero Units Synthetic Street": "excluded",
            }
            for item in result["items"]:
                assert item["fit"]["buy_box_id"] == box["id"]
                assert item["fit"]["buy_box_version"] == 1
                assert item["fit"]["method"] == "property-buy-box-v1"
                assert all(check["explanation"] for check in item["fit"]["checks"])
                assert item["property"]["evidence_status"] == "unreviewed"
                assert item["property"]["independently_verified"] is False
            tennessee = next(item for item in result["items"] if item["property"]["state"] == "TN")
            assert any(check["status"] == "unknown" for check in tennessee["fit"]["checks"])
            updated = request(
                "PUT",
                "/property-buy-box",
                owner,
                json={**criteria, "min_units": 21, "expected_version": 1},
            )
            assert updated.status_code == 200 and updated.json()["buy_box"]["version"] == 2, (
                updated.text
            )
            assert (
                request(
                    "PUT", "/property-buy-box", owner, json={**criteria, "expected_version": 1}
                ).status_code
                == 409
            )
            reloaded = request("GET", "/property-buy-box", owner).json()["buy_box"]
            assert reloaded["version"] == 2 and reloaded["min_units"] == 21
            changed = request("GET", "/property-buy-box/properties", owner).json()
            assert (
                next(
                    item
                    for item in changed["items"]
                    if item["property"]["address"] == "20 Synthetic Units Street"
                )["fit"]["status"]
                == "excluded"
            )
            assert (
                request("GET", "/property-buy-box/export?expected_version=1", owner).status_code
                == 409
            )
            exported = request("GET", "/property-buy-box/export?expected_version=2", owner)
            assert exported.status_code == 200, exported.text
            exported_rows = list(csv.DictReader(io.StringIO(exported.text.lstrip("\ufeff"))))
            assert len(exported_rows) == len(fixtures)
            assert all(row["buy_box_version"] == "2" for row in exported_rows)
            assert all(
                row["evidence_status"] == "unreviewed" and row["independently_verified"] == "false"
                for row in exported_rows
            )
            assert "Synthetic document, page 2" in exported.text
            assert "property-buy-box-v1" in exported.text
            # Two concurrent current-version writes must yield exactly one update.
            gate = Barrier(2)

            def competing_update(number):
                gate.wait(timeout=10)
                return request(
                    "PUT",
                    "/property-buy-box",
                    owner,
                    json={
                        **criteria,
                        "name": f"Synthetic concurrent {number}",
                        "expected_version": 2,
                    },
                )

            with ThreadPoolExecutor(max_workers=2) as workers:
                responses = list(workers.map(competing_update, range(2)))
            assert sorted(response.status_code for response in responses) == [200, 409]
            winner = request("GET", "/property-buy-box", owner).json()["buy_box"]
            assert winner["version"] == 3
            assert request("GET", "/property-buy-box", outsider).json() == {"buy_box": None}
            assert request("GET", "/property-buy-box/properties", outsider).json()["items"] == []
            # The unique organization constraint also closes simultaneous first-save races.
            create_gate = Barrier(2)

            def competing_create(number):
                create_gate.wait(timeout=10)
                return request(
                    "PUT",
                    "/property-buy-box",
                    outsider,
                    json={**criteria, "name": f"Synthetic outside {number}"},
                )

            with ThreadPoolExecutor(max_workers=2) as workers:
                responses = list(workers.map(competing_create, range(2)))
            assert sorted(response.status_code for response in responses) == [200, 409]
            assert request("GET", "/property-buy-box", owner).json()["buy_box"] == winner
            added = request(
                "POST",
                f"/organizations/{owner['organization_id']}/members",
                owner,
                json={"email": viewer_email, "role": "viewer"},
            )
            assert added.status_code == 201, added.text
            switched = request(
                "POST",
                "/auth/switch-org",
                viewer,
                json={"organization_id": owner["organization_id"]},
            )
            assert switched.status_code == 200
            shared_viewer = switched.json()
            assert request("GET", "/property-buy-box/properties", shared_viewer).status_code == 200
            assert (
                request(
                    "PUT",
                    "/property-buy-box",
                    shared_viewer,
                    json={**criteria, "expected_version": 3},
                ).status_code
                == 403
            )
            assert request("GET", "/buy-box", owner).json() == original_legacy
            after = request("GET", f"/deals/{original_deal['id']}", owner).json()
            assert after == original_deal
            context = set_current_context(
                RequestContext(outsider["organization_id"], outsider["user_id"])
            )
            try:
                with factory() as db:
                    assert (
                        db.execute(
                            text("SELECT id FROM property_buy_boxes WHERE id=:id"),
                            {"id": box["id"]},
                        ).first()
                        is None
                    )
                    assert (
                        db.execute(
                            text("UPDATE property_buy_boxes SET name=name WHERE id=:id"),
                            {"id": box["id"]},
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
