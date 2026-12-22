"""Tenant-safe read workflow on real application routes; synthetic local evidence."""

import hashlib
import json
from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import event

from app.models.ingestion import PermitRecord, RawSourceRecord
from app.services.demo_access import demo_path_allowed
from app.services.security import create_access_token
from tests.investigation_brief_fixtures import seed_brief


def headers(a):
    return {
        "Authorization": "Bearer "
        + create_access_token(user_id=a["user_id"], org_id=a["organization_id"])
    }


def path(a):
    return "/ingestion/permits/" + a["permit_id"] + "/investigation-brief"


def test_viewer_brief_is_stable_readonly_and_counterevidence_is_cited(client, db):
    a = seed_brief(db)
    db.commit()
    statements = []

    def capture(_c, _cursor, sql, _parameters, _context, _many):
        statements.append(sql.lstrip().upper())

    engine = db.get_bind()
    event.listen(engine, "before_cursor_execute", capture)
    try:
        first = client.get(path(a), headers=headers(a))
        second = client.get(path(a), headers=headers(a))
    finally:
        event.remove(engine, "before_cursor_execute", capture)
    assert first.status_code == 200, first.text
    b = first.json()
    assert b["evidence_fingerprint"] == second.json()["evidence_fingerprint"]
    assert first.headers["cache-control"] == "no-store"
    assert b["observation"]["changed_fields"] == ["updated"]
    assert "does not establish project progress" in b["observation"]["summary"]
    assert b["companies"][0]["review_status"] == "candidate"
    assert b["hypotheses"][0]["confidence"] == "unassessed"
    assert (
        b["counterevidence"] and a["graph_evidence_id"] in b["counterevidence"][0]["evidence_ids"]
    )
    cited = {s["evidence_id"] for s in b["sources"]}
    assert all(set(e["evidence_ids"]) <= cited for e in b["related_entities"])
    assert not any(
        s.startswith(("INSERT", "UPDATE", "DELETE", "CREATE", "ALTER", "DROP")) for s in statements
    )


def test_other_tenant_is_not_disclosed_and_source_pointer_corruption_refused(client, db):
    a = seed_brief(db)
    other = seed_brief(db)
    db.commit()
    assert client.get(path(other), headers=headers(a)).status_code == 404
    permit = db.get(PermitRecord, a["permit_id"])
    permit.latest_raw_record_id = other["raw_id"]
    db.commit()
    assert client.get(path(a), headers=headers(a)).status_code == 404


def test_non_ascii_payload_byte_cap_is_honest(client, db):
    a = seed_brief(db)
    db.commit()
    payload = {"description": "界" * 24000, "updated": 102}
    encoded = json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode()
    assert len(encoded) > 65536 and len(json.dumps(payload, ensure_ascii=False)) < 65536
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
    response = client.get(path(a), headers=headers(a))
    assert response.status_code == 200, response.text
    b = response.json()
    assert b["limits"]["payload_unavailable"] and b["observation"]["kind"] == "unavailable"
    assert "界" * 50 not in response.text


def test_demo_allowlist_is_readonly_and_exact():
    route = "/ingestion/permits/11111111-1111-1111-1111-111111111111/investigation-brief"
    assert demo_path_allowed("GET", route)
    for method in ["POST", "PUT", "PATCH", "DELETE"]:
        assert not demo_path_allowed(method, route)
    for suffix in ["/execute", "/raw", "/other"]:
        assert not demo_path_allowed("GET", route + suffix)


def test_first_observation_does_not_invent_previous_state(client, db):
    a = seed_brief(db, versions=1)
    db.commit()
    r = client.get(path(a), headers=headers(a))
    assert r.status_code == 200
    b = r.json()
    assert (
        b["observation"]["kind"] == "first_observation"
        and b["observation"]["previous_raw_id"] is None
    )
    assert (
        b["observation"]["changed_fields"] == []
        and "no earlier project state" in b["observation"]["summary"]
    )


def test_rejected_company_review_is_counterevidence_with_its_own_source(client, db):
    from sqlalchemy import select

    from app.models.brand import PermitBrandMatch

    a = seed_brief(db)
    db.commit()
    company_match = db.scalar(
        select(PermitBrandMatch).where(PermitBrandMatch.permit_id == a["permit_id"])
    )
    company_match.review_status = "rejected"
    db.commit()
    r = client.get(path(a), headers=headers(a))
    assert r.status_code == 200, r.text
    b = r.json()
    contradiction = next(c for c in b["counterevidence"] if "was rejected" in c["statement"])
    assert contradiction["evidence_ids"] == [company_match.id]
    assert next(s for s in b["sources"] if s["evidence_id"] == company_match.id)["content_hash"]


def test_ambiguous_history_abstains(client, db):
    a = seed_brief(db)
    db.commit()
    current = db.get(RawSourceRecord, a["raw_id"])
    payload = {"updated": 999, "status": "In Review"}
    raw = RawSourceRecord(
        id=str(uuid4()),
        organization_id=a["organization_id"],
        source_id=a["source_id"],
        run_id=a["run_id"],
        external_record_id="BRIEF-LOCAL-001",
        record_type="permit",
        content_hash="f" * 64,
        payload=payload,
        received_at=current.received_at,
    )
    db.add(raw)
    db.flush()
    db.get(PermitRecord, a["permit_id"]).latest_raw_record_id = raw.id
    db.commit()
    r = client.get(path(a), headers=headers(a))
    assert r.status_code == 200, r.text
    b = r.json()
    assert (
        b["limits"]["history_truncated"]
        and b["observation"]["kind"] == "unavailable"
        and b["observation"]["changed_fields"] == []
    )


def test_authenticated_demo_can_read_own_brief_but_cannot_write(client, db, monkeypatch):
    # Config-reload tests replace app.config in sys.modules. Patch the actual
    # module retained by the claim validator, not a subsequently imported copy.
    from app.services.demo_access import config as demo_config

    monkeypatch.setattr(demo_config, "DEMO_ENABLED", True)
    a = seed_brief(db, demo=True)
    db.commit()
    h = {
        "Authorization": "Bearer "
        + create_access_token(user_id=a["user_id"], org_id=a["organization_id"], demo=True)
    }
    r = client.get(path(a), headers=h)
    assert r.status_code == 200, r.text
    assert client.post(path(a), headers=h, json={}).status_code == 403
