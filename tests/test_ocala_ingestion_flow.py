"""Synthetic index/PDF-to-database flow through the real Ocala connector."""
import hashlib
import json
from types import SimpleNamespace

import pytest

from app.db import Base
from app.models.ingestion import IngestionRun, PermitRecord, RawSourceRecord
from app.models.organization import Organization
from app.schemas.ingestion import FieldMappingCreate, IngestionSourceCreate
from app.services.ingestion import service
from app.services.ingestion.connectors.ocala_reports import (
    ENDPOINT,
    SAFE_FIELDS,
    OcalaPermitReportsConnector,
)
from app.utils.org_scope import (
    SYSTEM_USER_ID,
    RequestContext,
    reset_current_context,
    set_current_context,
)

SOURCE_URL = "https://www.ocalafl.gov/home/showpublisheddocument/33396/639298085979016371"


def _pdf_bytes(valuation):
    text = "\n".join((
        "Permit Report", "City of Ocala", "11/1/2026", "Through", "11/7/2026",
        "BLD26-1001", "COMM BLDG", "100 NE10THST", f"${valuation}",
        "5/19/2026", "NEW COMMERCIAL", "12345-000-00", "$1000.00",
        "11/3/2026", "ISSUED", "SYNTHETIC PROJECT", "$1000.00",
        "Contact Type", "Synthetic Private Person", "secret@example.test",
        "555-123-4567", "999 PRIVATE MAILING LANE", "Total Number of Permits:", "1",
    ))
    return b"%PDF-synthetic\n" + text.encode()


def _source(db):
    fields = SAFE_FIELDS | {"source_url", "city", "state", "jurisdiction"}
    return service.create_source(db, IngestionSourceCreate(
        key="ocala_synthetic_issued_reports", name="Synthetic Ocala issued reports",
        adapter="ocala_issued_reports", record_type="permit", jurisdiction="Ocala, FL",
        base_url=ENDPOINT, is_active=True,
        settings={"reconciliation_mode": "incremental", "connector": {}},
        field_mappings=[FieldMappingCreate(
            source_field=field, canonical_field=field,
            is_required=field == "source_record_id",
        ) for field in sorted(fields)],
    ))


def _org_snapshot(db, org_id):
    # Include graph/evidence/run tables, not just the normalized permit row.
    return {
        table.name: [dict(row) for row in db.execute(
            table.select().where(table.c.organization_id == org_id)
        ).mappings()]
        for table in Base.metadata.sorted_tables if "organization_id" in table.c
    }


def test_ocala_safe_headers_persist_idempotently_and_revise_with_tenant_isolation(db, monkeypatch):
    import pypdf

    pdf_bytes = _pdf_bytes("150000")
    original_digest = hashlib.sha256(pdf_bytes).hexdigest()
    calls = []

    def get_bytes(url, *, max_bytes, headers=None):
        calls.append(url)
        if url == ENDPOINT:
            body = f'<a href="{SOURCE_URL}">PR 2026 11 - 7</a>'.encode()
            content_type = "text/html"
        else:
            assert url == SOURCE_URL
            body, content_type = pdf_bytes, "application/pdf"
        assert len(body) <= max_bytes
        return body, {"Content-Type": content_type}

    def pdf_reader(stream):
        text = stream.read().split(b"\n", 1)[1].decode()
        return SimpleNamespace(is_encrypted=False, pages=[
            SimpleNamespace(extract_text=lambda: text),
        ])

    monkeypatch.setattr(pypdf, "PdfReader", pdf_reader)

    def build_connector(adapter, config):
        assert adapter == "ocala_issued_reports"
        assert config["endpoint"] == ENDPOINT
        return OcalaPermitReportsConnector(
            endpoint=config["endpoint"], http_client=SimpleNamespace(get_bytes=get_bytes),
        )

    monkeypatch.setattr(service, "build_connector", build_connector)
    for org_id in ("ocala-target", "ocala-other"):
        db.add(Organization(id=org_id, name=org_id, slug=org_id))
    db.commit()

    token = set_current_context(RequestContext("ocala-other", SYSTEM_USER_ID))
    try:
        other_source = _source(db)
        other_run = service.execute_source_run(db, other_source)
        assert other_run.status == "completed" and other_run.records_inserted == 1, other_run.error_message
        other_snapshot = _org_snapshot(db, "ocala-other")
    finally:
        reset_current_context(token)

    token = set_current_context(RequestContext("ocala-target", SYSTEM_USER_ID))
    try:
        source = _source(db)
        first = service.execute_source_run(db, source)
        assert (first.status, first.records_seen, first.records_inserted, first.records_failed) == (
            "completed", 1, 1, 0,
        )
        permit = db.query(PermitRecord).filter_by(source_id=source.id).one()
        identity = permit.id
        original_raw_id = permit.latest_raw_record_id
        assert permit.external_record_id == "BLD26-1001"
        assert (permit.city, permit.state, permit.jurisdiction) == ("Ocala", "FL", "Ocala, FL")
        assert permit.source_url == SOURCE_URL

        second = service.execute_source_run(db, source)
        assert (second.status, second.records_seen, second.records_inserted,
                second.records_updated, second.records_failed) == ("completed", 1, 0, 0, 0)
        assert db.query(RawSourceRecord).filter_by(source_id=source.id).count() == 1

        pdf_bytes = _pdf_bytes("175000")
        revised = service.execute_source_run(db, source)
        assert (revised.status, revised.records_inserted, revised.records_updated,
                revised.records_failed) == ("completed", 0, 1, 0)
        db.refresh(permit)
        assert permit.id == identity and permit.external_record_id == "BLD26-1001"
        assert float(permit.valuation) == 175000
        assert permit.latest_raw_record_id != original_raw_id
        assert db.query(PermitRecord).filter_by(source_id=source.id).count() == 1
        raw_rows = db.query(RawSourceRecord).filter_by(source_id=source.id).all()
        assert len(raw_rows) == 2
        assert {row.payload["_report"]["pdf_sha256"] for row in raw_rows} == {
            original_digest, hashlib.sha256(pdf_bytes).hexdigest(),
        }
        for row in raw_rows:
            assert set(row.payload) == SAFE_FIELDS | {
                "source_url", "city", "state", "jurisdiction", "_report",
            }
            assert row.payload["source_url"] == SOURCE_URL
            assert set(row.payload["_report"]) == {"pdf_sha256", "source_url", "report_window"}
            assert row.payload["_report"]["source_url"] == SOURCE_URL
            assert row.payload["_report"]["report_window"] == ["2026-11-01", "2026-11-07"]
            serialized = json.dumps(row.payload)
            for contact in ("Private", "secret@example.test", "555-123-4567",
                            "PRIVATE MAILING", "Contact Type", "SYNTHETIC PROJECT"):
                assert contact not in serialized
        assert db.query(IngestionRun).filter_by(source_id=source.id).count() == 3
        with pytest.raises(ValueError, match="source not found"):
            service.execute_source_run(db, other_source)
        assert _org_snapshot(db, "ocala-other") == other_snapshot
        assert calls == [ENDPOINT, SOURCE_URL] * 4
    finally:
        reset_current_context(token)
