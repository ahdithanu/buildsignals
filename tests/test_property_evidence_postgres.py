"""Unified property evidence acceptance on an owned restricted PostgreSQL target.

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


def test_evidence_snapshot_concurrency_rls_and_unchanged_research(monkeypatch):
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
            for table in ("property_evidence_claims", "property_intake_records"):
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
        pytest.fail("Evidence acceptance must not fetch external sources or models")

    import app.routes.property_evidence as evidence_routes

    actual_view = evidence_routes.view
    observed_read_contracts = []

    def checked_view(db, organization_id, property_id, read_contract):
        assert db.execute(text("SHOW transaction_isolation")).scalar_one() == "repeatable read"
        assert db.execute(text("SHOW transaction_read_only")).scalar_one() == "on"
        assert (
            db.execute(text("SELECT current_setting('app.current_org')")).scalar_one()
            == organization_id
        )
        observed_read_contracts.append(read_contract)
        return actual_view(db, organization_id, property_id, read_contract)

    monkeypatch.setattr(evidence_routes, "view", checked_view)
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
                email = f"evidence-{label}-{nonce}@example.com"
                response = request(
                    "POST",
                    "/auth/register",
                    json={
                        "email": email,
                        "password": PASSWORD,
                        "full_name": "Synthetic " + label,
                        "organization_name": "Synthetic evidence " + label,
                    },
                )
                assert response.status_code == 201, response.text
                return response.json(), email

            owner, _ = register("owner")
            outsider, _ = register("outsider")
            viewer, viewer_email = register("viewer")
            fixtures = [
                property_row(
                    "Synthetic Zero Evidence", unit_count="0", owner_of_record="", parcel_id=""
                ),
                property_row(
                    "Synthetic Missing Evidence",
                    unit_count="",
                    source_name="",
                    source_reference="",
                    source_record_id="",
                    checked_date="",
                ),
            ]
            files = {"file": ("synthetic-evidence.csv", payload(*fixtures), "text/csv")}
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
            properties = request("GET", "/property-intake", owner).json()["items"]
            original_properties = properties
            property_id = next(
                p["id"] for p in properties if p["address"] == "Synthetic Zero Evidence"
            )
            missing_id = next(
                p["id"] for p in properties if p["address"] == "Synthetic Missing Evidence"
            )
            path = f"/property-evidence/{property_id}"
            criteria = {
                "name": "Synthetic zero fit",
                "state": "OH",
                "min_units": 0,
                "max_units": 0,
                "expected_version": 0,
            }
            assert request("PUT", "/property-buy-box", owner, json=criteria).status_code == 200
            original_fit = request("GET", "/property-buy-box/properties", owner).json()
            deal = request(
                "POST",
                "/deals",
                owner,
                json={
                    "name": "SYNTHETIC unchanged evidence deal",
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
            baseline = request("GET", path, owner)
            assert baseline.status_code == 200, baseline.text
            assert baseline.headers["cache-control"] == "no-store"
            initial = baseline.json()
            assert initial["read_contract"] == "postgresql_repeatable_read_read_only"
            facts = {fact["fact_key"]: fact for fact in initial["facts"]}
            assert (
                facts["unit_count"]["status"] == "recorded"
                and facts["unit_count"]["values"][0]["value"] == 0
            )
            assert facts["owner_of_record"]["status"] == "missing"
            assert initial["coverage_complete"] is True
            assert {value["status"] for value in initial["coverage"].values()} == {"not_connected"}
            missing = request("GET", f"/property-evidence/{missing_id}", owner).json()
            assert "unit_count" in missing["summary"]["missing_fact_keys"]
            assert any(claim["warnings"] for claim in missing["claims"])
            claim = {
                "fact_key": "unit_count",
                "value": 30,
                "source_name": "Synthetic second document",
                "source_reference": "Synthetic recorded document 2",
                "checked_date": "2026-12-25",
                "as_of_date": "2026-01-01",
                "property_match": "analyst_asserted",
            }
            barrier = Barrier(2)

            def competing_create(_number):
                barrier.wait(timeout=10)
                return request("POST", path + "/claims", owner, json=claim)

            with ThreadPoolExecutor(max_workers=2) as workers:
                responses = list(workers.map(competing_create, range(2)))
            assert sorted(response.status_code for response in responses) == [200, 201], [
                r.text for r in responses
            ]
            assert len({r.json()["claim"]["id"] for r in responses}) == 1
            claim_id = responses[0].json()["claim"]["id"]
            conflict = request("GET", path, owner).json()
            assert "unit_count" in conflict["summary"]["conflicting_fact_keys"]
            assert (
                conflict["summary"]["active_claim_count"]
                == initial["summary"]["active_claim_count"] + 1
            )
            assert (
                request(
                    "GET",
                    path + "/export?expected_fingerprint=" + initial["snapshot_fingerprint"],
                    owner,
                ).status_code
                == 409
            )
            exported = request(
                "GET",
                path + "/export?expected_fingerprint=" + conflict["snapshot_fingerprint"],
                owner,
            )
            assert exported.status_code == 200 and exported.json() == conflict, exported.text
            assert all(c["independently_verified"] is False for c in conflict["claims"])
            assert any(
                c["as_of_date"] == "2026-01-01" and c["checked_date"] == "2026-12-25"
                for c in conflict["claims"]
            )
            withdraw_gate = Barrier(2)

            def competing_withdraw(_number):
                withdraw_gate.wait(timeout=10)
                return request(
                    "POST",
                    path + f"/claims/{claim_id}/withdraw",
                    owner,
                    json={"reason": "Synthetic duplicate property match disproved"},
                )

            with ThreadPoolExecutor(max_workers=2) as workers:
                withdrawals = list(workers.map(competing_withdraw, range(2)))
            assert all(r.status_code == 200 for r in withdrawals), [r.text for r in withdrawals]
            assert sorted(r.json()["changed"] for r in withdrawals) == [False, True]
            withdrawn = request("GET", path, owner).json()
            assert "unit_count" not in withdrawn["summary"]["conflicting_fact_keys"]
            retained = next(c for c in withdrawn["claims"] if c["id"] == claim_id)
            assert (
                retained["withdrawn_at"]
                and retained["withdrawal_reason"] == "Synthetic duplicate property match disproved"
            )
            replay = request("POST", path + "/claims", owner, json=claim)
            assert replay.status_code == 200 and replay.json()["claim"]["withdrawn_at"]
            assert request("GET", path, outsider).status_code == 404
            assert request("POST", path + "/claims", outsider, json=claim).status_code == 404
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
            assert request("GET", path, shared_viewer).status_code == 200
            assert request("POST", path + "/claims", shared_viewer, json=claim).status_code == 403
            assert (
                request(
                    "POST",
                    path + f"/claims/{claim_id}/withdraw",
                    shared_viewer,
                    json={"reason": "Forbidden"},
                ).status_code
                == 403
            )
            assert request("GET", "/property-intake", owner).json()["items"] == original_properties
            assert request("GET", "/property-buy-box/properties", owner).json() == original_fit
            assert request("GET", f"/deals/{original_deal['id']}", owner).json() == original_deal
            assert request("GET", "/buy-box", owner).json() == original_legacy
            assert len(observed_read_contracts) >= 7
            assert set(observed_read_contracts) == {"postgresql_repeatable_read_read_only"}
            # Seed a bounded synthetic cohort through the restricted role, then race
            # the final available slot through HTTP. The subject row lock must cap it.
            from app.models.property_evidence import PropertyEvidenceClaim

            context = set_current_context(
                RequestContext(owner["organization_id"], owner["user_id"])
            )
            try:
                with factory() as db:
                    db.add_all(
                        [
                            PropertyEvidenceClaim(
                                organization_id=owner["organization_id"],
                                property_id=missing_id,
                                fact_key="owner_of_record",
                                value=f"Synthetic bounded claim {number}",
                                content_sha256=f"{number:064x}",
                                property_match="unconfirmed",
                            )
                            for number in range(199)
                        ]
                    )
                    db.commit()
            finally:
                reset_current_context(context)
            cap_gate = Barrier(2)

            def competing_final_slot(number):
                cap_gate.wait(timeout=10)
                return request(
                    "POST",
                    f"/property-evidence/{missing_id}/claims",
                    owner,
                    json={"fact_key": "owner_of_record", "value": f"Synthetic final slot {number}"},
                )

            with ThreadPoolExecutor(max_workers=2) as workers:
                capped = list(workers.map(competing_final_slot, range(2)))
            assert sorted(r.status_code for r in capped) == [201, 409], [r.text for r in capped]
            capped_view = request("GET", f"/property-evidence/{missing_id}", owner).json()
            assert len([c for c in capped_view["claims"] if c["origin"] == "manual"]) == 200
            assert capped_view["coverage_complete"] is True
            context = set_current_context(
                RequestContext(outsider["organization_id"], outsider["user_id"])
            )
            try:
                with factory() as db:
                    assert (
                        db.execute(
                            text("SELECT id FROM property_evidence_claims WHERE id=:id"),
                            {"id": claim_id},
                        ).first()
                        is None
                    )
                    assert (
                        db.execute(
                            text("UPDATE property_evidence_claims SET note=note WHERE id=:id"),
                            {"id": claim_id},
                        ).rowcount
                        == 0
                    )
                    db.rollback()
            finally:
                reset_current_context(context)
            # PostgreSQL CHECK must reject SQL NULL, not only API validation.
            from sqlalchemy.exc import IntegrityError

            context = set_current_context(
                RequestContext(owner["organization_id"], owner["user_id"])
            )
            try:
                with factory() as db:
                    with pytest.raises(IntegrityError) as invalid_withdrawal:
                        db.execute(
                            text(
                                "UPDATE property_evidence_claims SET withdrawal_reason=NULL WHERE id=:id"
                            ),
                            {"id": claim_id},
                        )
                        db.commit()
                    assert (
                        invalid_withdrawal.value.orig.diag.constraint_name
                        == "ck_property_evidence_withdrawal"
                    )
                    db.rollback()
            finally:
                reset_current_context(context)
            # A same-tenant claim cannot be attached to another tenant's property even through SQL.
            context = set_current_context(
                RequestContext(outsider["organization_id"], outsider["user_id"])
            )
            try:
                with factory() as db:
                    from sqlalchemy.exc import IntegrityError

                    with pytest.raises(IntegrityError) as rejected:
                        db.execute(
                            text(
                                "INSERT INTO property_evidence_claims (id,organization_id,property_id,fact_key,value,content_sha256,property_match,created_at) VALUES (:id,:org,:property,'owner_of_record',CAST(:value AS JSON),:digest,'unconfirmed',CURRENT_TIMESTAMP)"
                            ),
                            {
                                "id": str(uuid4()),
                                "org": outsider["organization_id"],
                                "property": property_id,
                                "digest": uuid4().hex + uuid4().hex,
                                "value": '"Synthetic cross-tenant"',
                            },
                        )
                        db.commit()
                    assert (
                        rejected.value.orig.diag.constraint_name
                        == "fk_property_evidence_tenant_property"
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
