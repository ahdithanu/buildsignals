"""Annual research availability is independent of measured tenant permit coverage."""
from datetime import datetime, timezone

import pytest
from sqlalchemy import event
from sqlalchemy.exc import OperationalError

from app.models.ingestion import IngestionSource
from app.models.organization_membership import MemberRole, OrganizationMembership
from app.services import investment_areas as areas
from app.services import permit_activity_scores as activity
from app.services.investment_model import rank_metros
from app.services.investment_reference import load_reference_snapshot
from app.utils.org_scope import RequestContext, reset_current_context, set_current_context
from tests.test_investment_areas import register, snapshot
from tests.test_map_coverage import _headers, inventory_writer

NOW = datetime(2026, 12, 22, tzinfo=timezone.utc)


def test_packaged_catalogue_contains_every_available_metro_without_network(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("No reference downloads")
    monkeypatch.setattr("app.services.investment_inputs.get_snapshot", forbidden)
    data = load_reference_snapshot()
    result = areas.research_metros(snapshot=data)
    ranked = {row["cbsa"]: row for row in rank_metros(data)}
    items = result.metros
    assert {item.cbsa for item in items} == set(data["context_metros"]) | set(ranked)
    assert len(items) > 2 and len({item.cbsa for item in items}) == len(items)
    assert [(item.name.casefold(), item.cbsa) for item in items] == sorted(
        (item.name.casefold(), item.cbsa) for item in items)
    assert sum(item.score is not None for item in items) == result.cohort_size == len(ranked)
    assert next(item for item in items if item.cbsa == "45300").score is None
    assert next(item for item in items if item.cbsa == "36100").score == ranked["36100"]["score"]
    assert result.year == 2025 and result.input_mode == "release_reference"
    assert "http" not in result.model_dump_json() and "sha256" not in result.model_dump_json()


def test_catalogue_api_auth_cache_and_sanitized_failure(client, monkeypatch):
    path = "/v1/investment-areas/metros"
    assert client.get(path).status_code == 401
    monkeypatch.setattr(areas, "current_snapshot", snapshot)
    user = register(client, "catalogue@example.test")
    headers = {"Authorization": f"Bearer {user['access_token']}"}
    response = client.get(path, headers=headers)
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    assert "Authorization" in response.headers["vary"]
    assert len(response.json()["metros"]) == 20
    assert not {"snapshot_id", "provenance", "local_evidence"}.intersection(response.json())
    def fail():
        raise RuntimeError("private-source-url and debug detail")
    monkeypatch.setattr(areas, "current_snapshot", fail)
    response = client.get(path, headers=headers)
    assert response.status_code == 503 and response.headers["retry-after"] == "60"
    assert "private" not in response.text


def test_region_totals_cover_all_pages_and_do_not_require_dates_or_coordinates(db):
    add = inventory_writer(db)
    for index in range(31):
        add(state="\tfl\n", jurisdiction=f"Town {index:02}", filed_at=None,
            latitude=None, longitude=None)
    add(state="FL", jurisdiction="town 00", filed_at=NOW)
    add(state="TX", jurisdiction="Town 00", filed_at=NOW)
    add(state="CA", jurisdiction="Unlocated", filed_at=None, latitude=None, longitude=None)
    add(state="invalid", jurisdiction=None)
    result = activity.get_permit_activity_regions(db, now=NOW)
    assert result.total_records == 35 and result.total_jurisdictions == 34
    assert result.measured_at == NOW
    assert {row.state: (row.total, row.jurisdictions) for row in result.regions} == {
        "FL": (32, 31), "TX": (1, 1), "CA": (1, 1), "__unknown__": (1, 1),
    }
    assert activity.get_permit_activity_scores(db, state="FL").next_offset == 25
    assert sum(row.total for row in result.regions) == result.total_records
    assert sum(row.jurisdictions for row in result.regions) == result.total_jurisdictions
    seen = []
    offset = 0
    while True:
        page = activity.get_permit_activity_scores(db, offset=offset)
        seen.extend(page.items)
        if page.next_offset is None:
            break
        offset = page.next_offset
    for region in result.regions:
        matching = [row for row in seen if row.state == region.state]
        assert sum(row.total for row in matching) == region.total
        assert len(matching) == region.jurisdictions


@pytest.mark.parametrize("flag,included", [(None, True), (False, True), (True, False),
    ("false", False), ({}, False), (0, False)])
def test_regions_use_same_context_type_rules_as_scores(db, flag, included):
    row = inventory_writer(db)()
    db.get(IngestionSource, row.source_id).settings = {"context_only": flag}
    db.flush()
    assert activity.get_permit_activity_regions(db).total_records == int(included)


def test_regions_are_tenant_fenced_and_one_select(db):
    inventory_writer(db, "region-a")(jurisdiction="Kept")
    inventory_writer(db, "region-b")(jurisdiction="Private other region")
    selects = []
    def capture(_conn, _cursor, statement, _parameters, _context, _many):
        if statement.lstrip().upper().startswith("SELECT"):
            selects.append(statement)
    token = set_current_context(RequestContext("region-a", "synthetic-viewer"))
    event.listen(db.bind, "before_cursor_execute", capture)
    try:
        result = activity.get_permit_activity_regions(db)
        assert result.total_records == result.total_jurisdictions == 1
        assert len(selects) == 1
    finally:
        event.remove(db.bind, "before_cursor_execute", capture)
        reset_current_context(token)


def test_region_api_reads_current_inventory_and_preserves_privacy(client, db):
    path = "/v1/permit-activity-regions"
    assert client.get(path).status_code == 401
    add = inventory_writer(db)
    add(state="TX", jurisdiction="First", filed_at=None)
    headers = _headers(db)
    first = client.get(path, headers=headers)
    assert first.status_code == 200, first.text
    assert first.headers["cache-control"] == "no-store" and "Cookie" in first.headers["vary"]
    assert first.json()["total_records"] == 1
    add(state="AZ", jurisdiction="Newly ingested", filed_at=NOW)
    db.commit()
    second = client.get(path, headers=headers)
    assert {row["state"] for row in second.json()["regions"]} == {"AZ", "TX"}
    assert second.json()["total_records"] == 2
    for forbidden in ("DO_NOT_EXPOSE_RAW", "private-provider", "Synthetic coverage", "source_id"):
        assert forbidden not in second.text


def test_region_database_failure_is_clean_retryable_503(client, db, monkeypatch):
    inventory_writer(db)()
    headers = _headers(db)
    def fail(*args, **kwargs):
        raise OperationalError("private SQL", {}, Exception("sensitive connection detail"))
    monkeypatch.setattr("app.routes.investment_areas.get_permit_activity_regions", fail)
    response = client.get("/v1/permit-activity-regions", headers=headers)
    assert response.status_code == 503
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["retry-after"] == "60"
    assert "private" not in response.text and "sensitive" not in response.text


@pytest.mark.parametrize("role", list(MemberRole))
def test_new_reads_require_current_membership_for_every_reader_role(client, db, monkeypatch, role):
    inventory_writer(db)()
    headers = _headers(db)
    member = db.query(OrganizationMembership).filter_by(organization_id="default-org").one()
    member.role = role
    db.commit()
    monkeypatch.setattr(areas, "current_snapshot", snapshot)
    paths = ("/v1/investment-areas/metros", "/v1/permit-activity-regions")
    for path in paths:
        assert client.get(path, headers=headers).status_code == 200
    db.delete(member)
    db.commit()
    for path in paths:
        assert client.get(path, headers=headers).status_code in (401, 403)
