from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from app.services.demo_access import DEMO_ORG_ID
from app.services.ingestion.catalog import load_catalog
from scripts import recurring_regions as worker


@pytest.mark.parametrize("key", [
    "seattle_wa_land_use_permits", "cincinnati_oh_building_permits",
])
def test_new_city_scopes_preserve_commercial_filters_and_coordinates(key):
    entry = worker.regional_entry(key, now=datetime(2026, 11, 9, tzinfo=timezone.utc))
    query = entry.settings["connector"]["query"]
    assert "applieddate >= '2026-10-10T00:00:00'" in query["$where"]
    assert "applieddate < '2026-11-10T00:00:00'" in query["$where"]
    assert "permitclass" in query["$where"]
    original = next(e for e in load_catalog() if e.key == key)
    assert query["$where"].startswith("(" + original.settings["connector"]["query"]["$where"] + ") AND ")
    assert entry.settings["connector"]["order_by"] == "applieddate DESC, :id ASC"
    assert "latitude" in query["$select"] and "longitude" in query["$select"]
    assert entry.settings["reconciliation_mode"] == "incremental"
    assert worker.SOURCES[key] == ("applieddate", "application")


def test_quarantined_source_is_not_silently_reactivated():
    entry = worker.regional_entry(
        "orlando_fl_permit_applications", now=datetime(2026, 10, 16, tzinfo=timezone.utc)
    )
    active = SimpleNamespace(base_url=entry.base_url, record_type=entry.record_type, is_active=True)
    quarantined = SimpleNamespace(base_url=entry.base_url, record_type=entry.record_type, is_active=False)
    mismatched = SimpleNamespace(base_url="https://other.example/x", record_type=entry.record_type, is_active=True)

    worker.ensure_reactivatable(active, entry)  # active source: no error
    with pytest.raises(RuntimeError, match="quarantined"):
        worker.ensure_reactivatable(quarantined, entry)
    with pytest.raises(ValueError, match="identity differs"):
        worker.ensure_reactivatable(mismatched, entry)


@pytest.mark.parametrize("key", sorted(worker.SOURCES))
def test_regional_scope_keeps_reviewed_bounds_and_rights(key):
    entry = worker.regional_entry(key, now=datetime(2026, 10, 16, tzinfo=timezone.utc))
    config = entry.settings["connector"]
    if entry.adapter not in {"arcgis", "socrata"}:
        assert config["max_records"] <= (250 if entry.adapter == "legistar" else 100)
        return
    predicate = config.get("where") if entry.adapter == "arcgis" else config["query"]["$where"]
    if key == "savannah_ga_commercial_building_permits":
        assert "09/16/2026" in predicate and "10/16/2026" in predicate
        assert "TIMESTAMP" not in predicate
    elif key == "texas_comptroller_sales_tax_locations":
        assert "2026-10-10" in predicate and "2026-10-17" in predicate
    else:
        assert "2026-09-16" in predicate and "2026-10-17" in predicate
    assert entry.settings["rights_basis"]
    assert entry.settings["reconciliation_mode"] == "incremental"
    assert config["page_size"] == 250
    assert config["max_retries"] == 1
    assert worker.SOURCES[key][0] in predicate


def test_unreviewed_sources_and_demo_tenant_are_not_accepted():
    with pytest.raises(KeyError):
        worker.regional_entry("diberville_ms_council_planning_agendas")
    with pytest.raises(ValueError, match="non-demo"):
        worker.refresh(next(iter(worker.SOURCES)), DEMO_ORG_ID)


def test_cincinnati_sort_is_sent_on_every_page():
    from app.services.ingestion.connectors.socrata import SocrataConnector

    calls = []

    def get_json(url, *, params, headers=None):
        calls.append(params)
        offset = params["$offset"]
        return [{":id": str(i)} for i in range(offset, min(offset + 250, 316))]

    entry = worker.regional_entry("cincinnati_oh_building_permits")
    config = entry.settings["connector"]
    connector = SocrataConnector(entry.base_url, page_size=250,
        order_by=config["order_by"], query=config["query"],
        http_client=SimpleNamespace(get_json=get_json))
    first = connector.fetch()
    second = connector.fetch(first.checkpoint)
    assert len(first.records) + len(second.records) == 316
    assert len({r[":id"] for r in (*first.records, *second.records)}) == 316
    assert not second.has_more
    assert [p["$offset"] for p in calls] == [0, 250]
    assert all(p["$order"] == "applieddate DESC, :id ASC" for p in calls)


@pytest.mark.parametrize("count", [0, 1001])
def test_empty_and_oversize_scopes_fail_before_canary(monkeypatch, count):
    monkeypatch.setattr(worker, "count_source", lambda entry: count)
    monkeypatch.setattr(worker, "validate_source_canary", lambda *a, **k: pytest.fail("No fetch expected"))
    with pytest.raises(ValueError, match="budget"):
        worker.verify(worker.regional_entry(next(iter(worker.SOURCES))))


def test_completed_keyset_cursor_is_not_mistaken_for_partial_ingestion():
    from types import SimpleNamespace

    run = SimpleNamespace(status="completed", records_failed=0, records_seen=43,
                          checkpoint={"keyset": {"folderrsn": "123"}})
    assert worker.run_reconciled(run, 43, 43)
    assert not worker.run_reconciled(run, 43, 44)
    run.status = "partial"
    assert not worker.run_reconciled(run, 43, 43)
    run.status, run.records_failed = "completed", 1
    assert not worker.run_reconciled(run, 43, 43)
