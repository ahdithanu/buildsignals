"""Descriptive tenant filing recency, never a fabricated investment rank."""
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from sqlalchemy import event

from app.models.ingestion import IngestionSource, PermitRecord
from app.services.permit_activity_scores import get_permit_activity_scores
from app.utils.org_scope import RequestContext, reset_current_context, set_current_context
from tests.test_map_coverage import _headers, inventory_writer

NOW = datetime(2026, 12, 7, 12, tzinfo=timezone.utc)


def scores(db, **kwargs):
    return get_permit_activity_scores(db, now=NOW, **kwargs)


def test_exact_date_boundaries_and_missing_are_not_collection_dates(db):
    add = inventory_writer(db)
    for filed in (NOW, NOW - timedelta(days=180), NOW - timedelta(days=180, microseconds=1),
                  None, NOW + timedelta(microseconds=1)):
        add(jurisdiction="Tampa", filed_at=filed, first_seen_at=NOW, issued_at=NOW,
            latitude=None, longitude=None)
    result = scores(db)
    row = result.items[0]
    assert row.model_dump() == dict(state="FL", jurisdiction="Tampa", total=5,
        dated=3, recent=2, undated=1, future_dated=1, score=66.7, status="available")
    assert result.measured_at == NOW
    assert result.window_start == NOW - timedelta(days=180)
    assert result.window_days == 180 and result.model_version == "permit-recency-v1"


def test_unknown_dates_and_unknown_geography_are_not_zero_scores(db):
    add = inventory_writer(db)
    add(jurisdiction="Undated", filed_at=None)
    add(jurisdiction="Old", filed_at=NOW - timedelta(days=181))
    add(jurisdiction="Future", filed_at=NOW + timedelta(days=1))
    add(jurisdiction=None, filed_at=NOW)
    add(state="invalid", jurisdiction="Unknown state", filed_at=NOW)
    rows = {row.jurisdiction: row for row in scores(db).items}
    assert rows["Old"].score == 0 and rows["Old"].status == "available"
    for name in ("Undated", "Future"):
        assert rows[name].score is None and rows[name].status == "missing_dates"
    for name in ("__unknown__", "Unknown state"):
        assert rows[name].score is None and rows[name].status == "unknown_geography"


def test_complete_case_normalized_groups_paginate_not_first_100_pins(db):
    add = inventory_writer(db)
    for index in range(125):
        add(state=" fl ", jurisdiction=" Tampa " if index % 2 else "tampa", filed_at=NOW)
    add(state="TX", jurisdiction="Tampa", filed_at=NOW)
    add(jurisdiction="Orlando", filed_at=NOW)
    first = scores(db, state="fL", limit=1)
    assert len(first.items) == 1 and first.items[0].jurisdiction == "Orlando"
    assert first.next_offset == 1 and first.previous_offset is None
    second = scores(db, state="FL", limit=1, offset=1)
    assert second.items[0].total == 125 and second.items[0].score == 100
    assert second.next_offset is None and second.previous_offset == 0
    assert scores(db, state="TX").items[0].total == 1
    assert scores(db, state="NJ").items == []
    assert scores(db, offset=100000).items == []


def test_supported_whitespace_does_not_create_scored_unknowns_or_duplicate_groups(db):
    add = inventory_writer(db)
    add(state="\tFL\n", jurisdiction="\tTampa\n", filed_at=NOW)
    add(state=" FL ", jurisdiction="Tampa", filed_at=NOW)
    add(state="FL", jurisdiction="\t\n\r\v\f\u00a0", filed_at=NOW)
    rows = {row.jurisdiction: row for row in scores(db).items}
    assert rows["Tampa"].total == 2 and rows["Tampa"].score == 100
    assert rows["__unknown__"].score is None
    assert rows["__unknown__"].status == "unknown_geography"


@pytest.mark.parametrize("flag,included", [(None, True), (False, True), (True, False),
    ("false", False), ("garbage", False), ({}, False), ([], False), (0, False), (1, False)])
def test_context_flag_has_explicit_type_semantics(db, flag, included):
    row = inventory_writer(db)(filed_at=NOW)
    db.get(IngestionSource, row.source_id).settings = {"context_only": flag}
    db.flush()
    assert bool(scores(db).items) is included


def test_tiny_nonzero_recency_can_round_to_zero_without_losing_its_counts(db):
    row = inventory_writer(db)(filed_at=NOW)
    db.add_all([PermitRecord(organization_id=row.organization_id, source_id=row.source_id,
        latest_raw_record_id=row.latest_raw_record_id, external_record_id=f"synthetic-rounding-{index}",
        normalization_hash="c" * 64, state="FL", jurisdiction="Orlando",
        filed_at=NOW - timedelta(days=181)) for index in range(2499)])
    db.flush()
    result = scores(db).items[0]
    assert result.score == 0 and result.recent == 1 and result.dated == 2500


def test_current_records_and_source_tenant_fence_exclude_context(db):
    add = inventory_writer(db)
    kept = add(filed_at=NOW)
    add(is_active=False, filed_at=NOW)
    add(retired_at=NOW, filed_at=NOW)
    add("planning")
    add("parcel")
    source = db.get(IngestionSource, kept.source_id)
    source.is_active = False  # Disabling collection does not erase retained evidence.
    db.flush()
    assert scores(db).items[0].total == 1
    source.settings = {"context_only": True}
    db.flush()
    assert scores(db).items == []
    source.settings = {"context_only": False}
    source.organization_id = str(uuid4())
    db.flush()
    assert scores(db).items == []


def test_tenant_fence_at_service_level_and_no_mutations_or_provider_calls(db, monkeypatch):
    own, foreign = "default-org", str(uuid4())
    inventory_writer(db, own)(jurisdiction="Tampa", filed_at=NOW)
    inventory_writer(db, foreign)(jurisdiction="FOREIGN_SECRET", filed_at=NOW)
    db.commit()
    def forbidden(*_args, **_kwargs):
        pytest.fail("Activity scoring must not call external providers/models")
    monkeypatch.setattr("urllib.request.urlopen", forbidden)
    monkeypatch.setattr("app.services.llm_client.get_default_llm_client", forbidden)
    sql = []
    connection = db.connection()
    def capture(_connection, _cursor, statement, _parameters, _context, _many):
        sql.append(statement)
    event.listen(connection, "before_cursor_execute", capture)
    token = set_current_context(RequestContext(own, "synthetic-reader"))
    try:
        result = scores(db)
    finally:
        reset_current_context(token)
        event.remove(connection, "before_cursor_execute", capture)
    assert [row.jurisdiction for row in result.items] == ["Tampa"]
    assert "FOREIGN_SECRET" not in result.model_dump_json()
    assert len(sql) == 1 and sql[0].lstrip().upper().startswith("SELECT")
    assert "GROUP BY" in sql[0].upper() and "LIMIT" in sql[0].upper()
    assert not db.new and not db.dirty and not db.deleted


@pytest.mark.parametrize("kwargs", [{"state": "ZZ"}, {"state": "FL' OR 1=1"},
    {"limit": 101}, {"limit": True}, {"offset": -1}, {"offset": 100001}])
def test_invalid_filters_fail_before_sql(db, kwargs):
    with pytest.raises(ValueError):
        scores(db, **kwargs)


def test_http_auth_cache_tenant_scope_and_no_internal_details(client, db):
    from app.services.demo_access import demo_path_allowed

    assert not demo_path_allowed("GET", "/v1/permit-activity-scores")
    row = inventory_writer(db)(jurisdiction="Tampa", filed_at=NOW)
    assert client.get("/v1/permit-activity-scores").status_code == 401
    headers = _headers(db)
    response = client.get("/v1/permit-activity-scores?state=FL", headers=headers)
    assert response.status_code == 200, response.text
    assert response.headers["Cache-Control"] == "no-store"
    assert "Authorization" in response.headers["Vary"]
    assert response.json()["items"][0]["jurisdiction"] == "Tampa"
    for forbidden in (row.source_id, row.latest_raw_record_id, "coverage-permit", "DO_NOT_EXPOSE_RAW"):
        assert forbidden not in response.text
    for query in ("state=ZZ", "limit=101", "offset=-1"):
        assert client.get(f"/v1/permit-activity-scores?{query}", headers=headers).status_code == 422
    other = str(uuid4())
    inventory_writer(db, other)(jurisdiction="Other", filed_at=NOW)
    other_headers = _headers(db, other)
    assert [item["jurisdiction"] for item in client.get(
        "/v1/permit-activity-scores", headers=other_headers).json()["items"]] == ["Other"]
