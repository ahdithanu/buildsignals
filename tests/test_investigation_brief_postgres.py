"""Actual PostgreSQL contract checks, limited to explicitly supplied disposable targets.

CI uses its ephemeral local PostGIS service and non-superuser table owner under
FORCE RLS. Local qualification may use a separately verified nonowner test role.
No default application database URL or production credentials are consumed.
"""

import hashlib
import json
import os
import re
from datetime import datetime, timezone
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

from app.db import _set_rls_org
from app.models.ingestion import PermitRecord, RawSourceRecord
from app.services.investigation_brief import build_brief_snapshot
from app.utils.org_scope import RequestContext, reset_current_context, set_current_context
from tests.investigation_brief_fixtures import seed_brief

pytestmark = pytest.mark.skipif(
    not os.environ.get("TEST_POSTGRES_URL"), reason="TEST_POSTGRES_URL not set"
)


@pytest.fixture()
def target():
    url = os.environ["TEST_POSTGRES_URL"]
    parsed = make_url(url)
    assert (
        parsed.get_backend_name() == "postgresql"
        and parsed.host in {"127.0.0.1", "localhost", "::1"}
        and not parsed.query
    )
    assert parsed.database == "dealsignal_test" or re.fullmatch(
        r"bs_snapshot_test_[0-9a-f]{32}", parsed.database or ""
    )
    engine = create_engine(
        url,
        json_serializer=lambda v: json.dumps(v, ensure_ascii=False),
        pool_size=1,
        max_overflow=0,
        pool_timeout=1,
    )
    with engine.connect() as check:
        role = check.execute(
            text("SELECT rolsuper,rolbypassrls FROM pg_roles WHERE rolname=current_user")
        ).one()
        assert role == (False, False)
        checks = check.execute(
            text(
                "SELECT count(*)=10 AND bool_and(c.relrowsecurity AND c.relforcerowsecurity AND pg_catalog.row_security_active(c.oid)) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='public' AND c.relname IN ('permit_records','ingestion_sources','ingestion_runs','raw_source_records','permit_brand_matches','brand_profiles','graph_entities','graph_entity_links','graph_relationships','graph_relationship_evidence')"
            )
        ).scalar_one()
        assert checks is True
    with Session(engine) as db:
        event.listen(db, "after_begin", _set_rls_org)
        a = seed_brief(db)
        db.commit()
        other = seed_brief(db)
        db.commit()
    token = set_current_context(RequestContext(a["organization_id"], a["user_id"]))
    try:
        yield engine, a, other
    finally:
        reset_current_context(token)
        engine.dispose()


def test_snapshot_is_readonly_repeatable_read_rls_and_does_not_assign_xid(target):
    engine, a, other = target
    seen = []

    def inspect(conn, cursor, statement, parameters, context, many):
        if statement.lstrip().upper().startswith("SELECT") and "permit_records" in statement:
            cursor.execute(
                "SELECT current_setting('transaction_read_only'),current_setting('transaction_isolation'),current_setting('app.current_org'),txid_current_if_assigned(),rolsuper,rolbypassrls FROM pg_roles WHERE rolname=current_user"
            )
            row = cursor.fetchone()
            assert row == ("on", "repeatable read", a["organization_id"], None, False, False)
            seen.append(True)

    event.listen(engine, "before_cursor_execute", inspect)
    try:
        with Session(engine) as auth:
            result = build_brief_snapshot(auth, a["permit_id"])
            assert result.observation.changed_fields == ["updated"]
            assert result.counterevidence and result.related_entities[0].is_current is False
        assert seen
    finally:
        event.remove(engine, "before_cursor_execute", inspect)


def test_other_tenant_and_corrupt_latest_raw_fail_closed(target):
    engine, a, other = target
    with Session(engine) as db:
        with pytest.raises(HTTPException) as e:
            build_brief_snapshot(db, other["permit_id"])
        assert e.value.status_code == 404
    with Session(engine) as db:
        event.listen(db, "after_begin", _set_rls_org)
        permit = db.get(PermitRecord, a["permit_id"])
        permit.latest_raw_record_id = other["raw_id"]
        db.commit()
    with Session(engine) as db:
        with pytest.raises(HTTPException) as e:
            build_brief_snapshot(db, a["permit_id"])
        assert e.value.status_code == 404


def test_utf8_payload_is_refused_before_transfer(target):
    engine, a, _ = target
    payload = {"updated": 103, "description": "界" * 24000}
    encoded = json.dumps(payload, ensure_ascii=False).encode()
    assert len(encoded) > 65536
    with Session(engine) as db:
        event.listen(db, "after_begin", _set_rls_org)
        raw = RawSourceRecord(
            id=str(uuid4()),
            organization_id=a["organization_id"],
            source_id=a["source_id"],
            run_id=a["run_id"],
            external_record_id="BRIEF-LOCAL-001",
            record_type="permit",
            content_hash=hashlib.sha256(encoded).hexdigest(),
            payload=payload,
            received_at=datetime.now(timezone.utc),
        )
        db.add(raw)
        db.flush()
        db.get(PermitRecord, a["permit_id"]).latest_raw_record_id = raw.id
        db.commit()
    with Session(engine) as db:
        b = build_brief_snapshot(db, a["permit_id"])
        assert b.limits.payload_unavailable and b.observation.kind == "unavailable"
        assert all(
            s.content_hash is None
            for s in b.sources
            if s.evidence_id == b.observation.current_raw_id
        )


def test_repeated_snapshots_keep_binding_and_return_pool_checkout(target):
    engine, a, _ = target
    with Session(engine) as db:
        b = build_brief_snapshot(db, a["permit_id"])
        first = b.evidence_fingerprint
        c = build_brief_snapshot(db, a["permit_id"])
        assert first == c.evidence_fingerprint
        assert engine.pool.checkedout() == 0


def test_authenticated_route_releases_auth_pool_checkout_before_snapshot(target):
    from fastapi.testclient import TestClient

    from app.db import get_db
    from app.main import app
    from app.services.security import create_access_token

    engine, a, _ = target

    def dependency():
        with Session(engine, autoflush=False) as db:
            event.listen(db, "after_begin", _set_rls_org)
            yield db

    previous = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = dependency
    try:
        token = create_access_token(user_id=a["user_id"], org_id=a["organization_id"])
        with TestClient(app) as client:
            r = client.get(
                "/ingestion/permits/" + a["permit_id"] + "/investigation-brief",
                headers={"Authorization": "Bearer " + token},
            )
            assert r.status_code == 200, r.text
            assert r.json()["observation"]["changed_fields"] == ["updated"]
        assert engine.pool.checkedout() == 0
    finally:
        if previous is None:
            app.dependency_overrides.pop(get_db, None)
        else:
            app.dependency_overrides[get_db] = previous


def test_concurrent_source_update_does_not_mix_snapshot_states(target):
    engine, a, _ = target
    changed = []

    def update_after_first_read(conn, cursor, statement, parameters, context, many):
        if "FROM permit_records" in statement and not changed:
            changed.append(True)
            writer = create_engine(os.environ["TEST_POSTGRES_URL"], poolclass=NullPool)
            try:
                with Session(writer) as db:
                    event.listen(db, "after_begin", _set_rls_org)
                    db.execute(
                        text(
                            "UPDATE ingestion_sources SET name=:name WHERE id=:id AND organization_id=:org"
                        ),
                        {
                            "name": "Changed after snapshot",
                            "id": a["source_id"],
                            "org": a["organization_id"],
                        },
                    )
                    db.commit()
            finally:
                writer.dispose()

    event.listen(engine, "after_cursor_execute", update_after_first_read)
    try:
        with Session(engine) as db:
            b = build_brief_snapshot(db, a["permit_id"])
    finally:
        event.remove(engine, "after_cursor_execute", update_after_first_read)
    assert changed
    assert (
        next(s for s in b.sources if s.evidence_id == a["raw_id"]).source_name
        == "Synthetic local filing source"
    )
    with Session(engine) as db:
        later = build_brief_snapshot(db, a["permit_id"])
    assert (
        next(s for s in later.sources if s.evidence_id == a["raw_id"]).source_name
        == "Changed after snapshot"
    )
    assert b.evidence_fingerprint != later.evidence_fingerprint
