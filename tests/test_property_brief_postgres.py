"""Property brief acceptance on an owned restricted PostgreSQL target.

The URL/UUID/physical marker guard is mandatory on every connection. Provision
and migrate a disposable local target independently; never point this at an
existing customer database. The test does not create schema or fetch sources.
"""

from __future__ import annotations

import csv
import io
import os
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


def test_brief_one_read_snapshot_exports_and_unchanged_underwriting(monkeypatch):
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
            for table in (
                "property_reviews",
                "property_intake_records",
                "property_evidence_claims",
                "property_buy_boxes",
            ):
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
        pytest.fail("Brief acceptance must not fetch external sources or models")

    monkeypatch.setattr("urllib.request.urlopen", no_external)
    monkeypatch.setattr("app.services.llm_client.get_default_llm_client", no_external)
    monkeypatch.setattr("app.middleware.auth_context.ALLOW_ANONYMOUS", False)
    assert isinstance(limiter, InMemoryRateLimiter)
    limiter.clear()
    lockout.clear()
    app.dependency_overrides[get_db] = override
    nonce = uuid4().hex
    observed = []
    writer = [None]
    denial = [False]
    try:
        with TestClient(app) as client:

            def request(method, path, identity=None, **kwargs):
                headers = (
                    {"Authorization": f"Bearer {identity['access_token']}"} if identity else {}
                )
                return client.request(method, "/v1" + path, headers=headers, **kwargs)

            def register(label):
                email = f"brief-{label}-{nonce}@example.com"
                result = request(
                    "POST",
                    "/auth/register",
                    json={
                        "email": email,
                        "password": PASSWORD,
                        "full_name": "Synthetic " + label,
                        "organization_name": "Synthetic brief " + label,
                    },
                )
                assert result.status_code == 201, result.text
                return result.json(), email

            owner, _ = register("owner")
            outsider, _ = register("outsider")
            viewer, viewer_email = register("viewer")
            editor, editor_email = register("editor")
            files = {
                "file": (
                    "synthetic-brief.csv",
                    payload(
                        property_row(
                            "Synthetic Brief Zero", unit_count="0", owner_of_record="", parcel_id=""
                        )
                    ),
                    "text/csv",
                )
            }
            preview = request("POST", "/property-intake/preview", owner, files=files)
            assert preview.status_code == 200, preview.text
            commit = request(
                "POST",
                "/property-intake/commit",
                owner,
                files=files,
                data={"preview_fingerprint": preview.json()["preview_fingerprint"]},
            )
            assert commit.status_code == 200 and commit.json()["imported"] == 1, commit.text
            original_properties = request("GET", "/property-intake", owner).json()["items"]
            pid = original_properties[0]["id"]
            path = f"/property-brief/{pid}"
            box = {
                "name": "Synthetic brief criteria",
                "state": "OH",
                "min_units": 0,
                "max_units": 0,
                "expected_version": 0,
            }
            assert request("PUT", "/property-buy-box", owner, json=box).status_code == 200
            review = {
                "status": "follow_up",
                "expected_version": 0,
                "note": "Synthetic source recheck",
                "follow_up_date": "2027-01-31",
            }
            assert request("PUT", f"/property-review/{pid}", owner, json=review).status_code == 200
            claim = {
                "fact_key": "unit_count",
                "value": 24,
                "source_name": "Synthetic competing record",
                "source_reference": "<script>not executable</script> [document](javascript:alert(1))",
                "checked_date": "2026-12-25",
                "as_of_date": "2026-01-01",
                "property_match": "unconfirmed",
            }
            added = request("POST", f"/property-evidence/{pid}/claims", owner, json=claim)
            assert added.status_code == 201, added.text
            claim_id = added.json()["claim"]["id"]
            original_fit = request("GET", "/property-buy-box/properties", owner).json()
            deal = request(
                "POST",
                "/deals",
                owner,
                json={
                    "name": "SYNTHETIC preserved brief deal",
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
            from sqlalchemy.exc import DBAPIError

            import app.services.property_brief as brief_service

            original_view = brief_service.evidence_view

            def checked_view(db, org, subject, contract):
                assert (
                    db.execute(text("SHOW transaction_isolation")).scalar_one() == "repeatable read"
                )
                assert db.execute(text("SHOW transaction_read_only")).scalar_one() == "on"
                assert (
                    db.execute(text("SELECT current_setting('app.current_org')")).scalar_one()
                    == org
                )
                observed.append(contract)
                if not denial[0]:
                    with pytest.raises(DBAPIError) as rejected:
                        with db.begin_nested():
                            db.execute(
                                text(
                                    "UPDATE property_reviews SET note=note WHERE property_id=:pid"
                                ),
                                {"pid": subject},
                            )
                    assert rejected.value.orig.pgcode == "25006"
                    denial[0] = True
                snapshot = original_view(db, org, subject, contract)
                if writer[0] is not None:
                    callback, writer[0] = writer[0], None
                    callback()
                return snapshot

            monkeypatch.setattr(brief_service, "evidence_view", checked_view)
            initial_response = request("GET", path, owner)
            assert initial_response.status_code == 200, initial_response.text
            initial = initial_response.json()
            assert initial_response.headers["cache-control"] == "no-store"
            assert initial["evidence"]["recorded_fit"]["status"] == "fit"
            assert initial["review"]["follow_up_date"] == "2027-01-31"
            assert "unit_count" in initial["evidence"]["summary"]["conflicting_fact_keys"]
            assert "owner_of_record" in initial["evidence"]["summary"]["missing_fact_keys"]
            assert initial["evidence"]["coverage"]["financing"]["status"] == "not_connected"
            assert initial["next_steps"] and len(initial["next_steps"]) <= 17
            assert request("GET", path, owner).json() == initial

            def exports(snapshot):
                query = "/export?expected_fingerprint=" + snapshot["snapshot_fingerprint"]
                raw = request("GET", path + query + "&format=json", owner)
                assert raw.status_code == 200 and raw.json() == snapshot, raw.text
                md = request("GET", path + query + "&format=markdown", owner)
                assert md.status_code == 200, md.text
                for expected in [
                    snapshot["snapshot_fingerprint"],
                    "Synthetic competing record",
                    "2026-12-25",
                    "2026-01-01",
                    "2027-01-31",
                    "Synthetic source recheck",
                ]:
                    assert (
                        expected.replace("-", "\\-")
                        if expected[:4].isdigit() and len(expected) == 10
                        else expected
                    ) in md.text
                summary = md.text.split("## Full snapshot:", 1)[0]
                assert "## Evidence summary" in summary and "### Unit count" in summary
                assert "- Recorded value: 0" in summary
                assert "Status: Apparent conflicting recorded values" in summary
                assert "Synthetic competing record" in summary and "Date checked:" in summary
                assert "### Owner of record" in summary and "Status: Missing fact" in summary
                assert "<script>" not in md.text and "](javascript:" not in md.text
                assert md.headers["cache-control"] == "no-store"
                return md.text

            exports(initial)

            def advance_review():
                with engine.begin() as connection:
                    connection.execute(
                        text("SELECT set_config('app.current_org',:org,true)"),
                        {"org": owner["organization_id"]},
                    )
                    assert (
                        connection.execute(
                            text(
                                "UPDATE property_reviews SET note='Synthetic concurrent commit',version=version+1,updated_at=now() WHERE property_id=:pid"
                            ),
                            {"pid": pid},
                        ).rowcount
                        == 1
                    )

            writer[0] = advance_review
            coherent = request("GET", path, owner)
            assert coherent.status_code == 200, coherent.text
            assert coherent.json()["review"] == initial["review"]
            assert coherent.json()["snapshot_fingerprint"] == initial["snapshot_fingerprint"]
            current = request("GET", path, owner).json()
            assert current["review"]["note"] == "Synthetic concurrent commit"
            assert current["review"]["version"] == 2
            assert (
                request(
                    "GET",
                    path + "/export?expected_fingerprint=" + initial["snapshot_fingerprint"],
                    owner,
                ).status_code
                == 409
            )
            assert request("GET", "/property-buy-box/properties", owner).json() == original_fit
            assert (
                request(
                    "PUT",
                    "/property-buy-box",
                    owner,
                    json={**box, "min_units": 1, "max_units": 300, "expected_version": 1},
                ).status_code
                == 200
            )
            assert (
                request(
                    "GET",
                    path + "/export?expected_fingerprint=" + current["snapshot_fingerprint"],
                    owner,
                ).status_code
                == 409
            )
            changed_box = request("GET", path, owner).json()
            assert changed_box["evidence"]["recorded_fit"]["status"] == "excluded"
            new_claim = request(
                "POST",
                f"/property-evidence/{pid}/claims",
                owner,
                json={**claim, "fact_key": "owner_of_record", "value": "Synthetic manual owner"},
            )
            assert new_claim.status_code == 201
            assert (
                request(
                    "GET",
                    path + "/export?expected_fingerprint=" + changed_box["snapshot_fingerprint"],
                    owner,
                ).status_code
                == 409
            )
            before_withdraw = request("GET", path, owner).json()
            assert (
                request(
                    "POST",
                    f"/property-evidence/{pid}/claims/{claim_id}/withdraw",
                    owner,
                    json={"reason": "Synthetic property match disproved"},
                ).status_code
                == 200
            )
            assert (
                request(
                    "GET",
                    path
                    + "/export?expected_fingerprint="
                    + before_withdraw["snapshot_fingerprint"],
                    owner,
                ).status_code
                == 409
            )
            final_fit = request("GET", "/property-buy-box/properties", owner).json()
            final_evidence = request("GET", f"/property-evidence/{pid}", owner).json()
            final_review = request("GET", "/property-review", owner).json()
            final = request("GET", path, owner).json()
            assert any(
                c["id"] == claim_id and c["withdrawn_at"] for c in final["evidence"]["claims"]
            )
            final_query = path + "/export?expected_fingerprint=" + final["snapshot_fingerprint"]
            assert request("GET", final_query + "&format=json", owner).json() == final
            final_md = request("GET", final_query + "&format=markdown", owner)
            assert (
                final_md.status_code == 200
                and "Synthetic property match disproved" in final_md.text
            )
            assert final["evidence"] == final_evidence
            for identity, email, role in [
                (viewer, viewer_email, "viewer"),
                (editor, editor_email, "editor"),
            ]:
                assert (
                    request(
                        "POST",
                        f"/organizations/{owner['organization_id']}/members",
                        owner,
                        json={"email": email, "role": role},
                    ).status_code
                    == 201
                )
                switched = request(
                    "POST",
                    "/auth/switch-org",
                    identity,
                    json={"organization_id": owner["organization_id"]},
                )
                assert switched.status_code == 200
                shared = switched.json()
                assert request("GET", path, shared).json() == final
                assert request("GET", final_query + "&format=json", shared).json() == final
            assert request("GET", path, outsider).status_code == 404
            assert request("GET", final_query, outsider).status_code == 404
            assert request("GET", "/property-brief/unavailable-property", owner).status_code == 404
            assert request("GET", path).status_code == 401
            assert request("GET", path + "/export", owner).status_code == 422
            assert request("GET", final_query + "&format=html", owner).status_code == 422
            with engine.begin() as connection:
                connection.execute(
                    text("SELECT set_config('app.current_org',:org,true)"),
                    {"org": outsider["organization_id"]},
                )
                assert (
                    connection.execute(
                        text("SELECT count(*) FROM property_intake_records WHERE id=:pid"),
                        {"pid": pid},
                    ).scalar_one()
                    == 0
                )
                assert (
                    connection.execute(
                        text("UPDATE property_reviews SET note=note WHERE property_id=:pid"),
                        {"pid": pid},
                    ).rowcount
                    == 0
                )
            assert request("GET", "/property-intake", owner).json()["items"] == original_properties
            assert request("GET", "/property-buy-box/properties", owner).json() == final_fit
            assert request("GET", f"/property-evidence/{pid}", owner).json() == final_evidence
            assert request("GET", "/property-review", owner).json() == final_review
            assert request("GET", f"/deals/{original_deal['id']}", owner).json() == original_deal
            assert request("GET", "/buy-box", owner).json() == original_legacy
            assert len(observed) >= 15 and set(observed) == {"postgresql_repeatable_read_read_only"}
            assert denial[0] is True and writer[0] is None
    finally:
        if previous is None:
            app.dependency_overrides.pop(get_db, None)
        else:
            app.dependency_overrides[get_db] = previous
        limiter.clear()
        lockout.clear()
        engine.dispose()
