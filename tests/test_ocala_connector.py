import json
import os
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

import app.services.ingestion.connectors.ocala_reports as ocala
from app.services.ingestion.connectors.base import (
    ConnectorRequestError,
    ConnectorResponseError,
    InvalidCheckpointError,
)

LATEST = "https://www.ocalafl.gov/home/showpublisheddocument/33396/639298085979016371"
OLDER = "https://www.ocalafl.gov/home/showpublisheddocument/33395/639298085979016370"
THIRD = "https://www.ocalafl.gov/home/showpublisheddocument/33394/639298085979016369"


def report(identifier="BLD26-1001", *, status="ISSUED", total=1):
    return f"""Permit Report
City of Ocala
11/1/2026
Through
11/7/2026
{identifier}
COMM BLDG
100 NE10THST
$150000
5/19/2026
NEW COMMERCIAL
12345-000-00
$1000.00
11/3/2026
{status}
SYNTHETIC PROJECT
$1000.00
Contact Type
Synthetic Private Person
555-123-4567
private@example.test
Total Number of Permits:
{total}
"""


class FakeHttp:
    def __init__(self, links=(LATEST,), bodies=None):
        self.html = "".join(f'<a href="{url}">PR 2026 11 - 7</a>' for url in links)
        self.bodies = bodies or {LATEST: b"%PDF-new"}
        self.calls = []

    def get_bytes(self, url, *, max_bytes, headers=None):
        self.calls.append((url, max_bytes))
        if url == ocala.ENDPOINT:
            return self.html.encode(), {}
        return self.bodies[url], {}


@pytest.fixture
def pdf(monkeypatch):
    import pypdf

    documents = {b"%PDF-new": [report()]}

    def reader(stream):
        pages = documents[stream.read()]
        return SimpleNamespace(is_encrypted=False,
                               pages=[SimpleNamespace(extract_text=lambda text=text: text) for text in pages])

    monkeypatch.setattr(pypdf, "PdfReader", reader)
    return documents


def test_safe_rows_persist_document_evidence_and_no_stage_inference(pdf):
    page = ocala.OcalaPermitReportsConnector(http_client=FakeHttp()).fetch_page()
    row = page.records[0]
    assert row["source_record_id"] == "BLD26-1001"
    assert row["city"] == "Ocala" and row["state"] == "FL"
    assert row["source_url"] == LATEST
    assert row["_report"]["source_url"] == LATEST
    assert row["_report"]["report_window"] == ["2026-11-01", "2026-11-07"]
    assert len(row["_report"]["pdf_sha256"]) == 64
    assert "approval_stage" not in row
    serialized = json.dumps([page.records, page.metadata])
    for secret in ("Private", "555", "example.test", "Contact Type", "SYNTHETIC PROJECT"):
        assert secret not in serialized
    assert "pages" not in page.metadata["reports"][0]


@pytest.mark.parametrize("status", ["HOLD", "IN REVIEW", "PENDING PRE DEMO\nINSPECTION"])
def test_native_status_not_upgraded_to_approved(pdf, status):
    pdf[b"%PDF-new"] = [report(status=status)]
    row = ocala.OcalaPermitReportsConnector(http_client=FakeHttp()).fetch().records[0]
    assert row["status"] == status.replace("\n", " ")
    assert "approval_stage" not in row


def test_latest_two_only_one_index_and_overlap_latest_wins(pdf):
    pdf[b"%PDF-old"] = [report(status="FINALED")]
    http = FakeHttp((THIRD, OLDER, LATEST), {LATEST: b"%PDF-new", OLDER: b"%PDF-old"})
    connector = ocala.OcalaPermitReportsConnector(http_client=http)
    page = connector.fetch()
    assert len(page.records) == 1
    assert page.records[0]["status"] == "ISSUED"
    assert [url for url, _ in http.calls] == [ocala.ENDPOINT, LATEST, OLDER]
    assert http.calls[0][1] == ocala.MAX_INDEX_BYTES
    assert all(size == ocala.MAX_PDF_BYTES for _, size in http.calls[1:])
    connector.fetch()
    assert len(http.calls) == 6  # A new run re-fetches both reports; no stale cache.


def test_hash_bound_checkpoint_resumes_and_rejects_revision(pdf):
    pdf[b"%PDF-old"] = [report("ELE26-1002")]
    http = FakeHttp((OLDER, LATEST), {LATEST: b"%PDF-new", OLDER: b"%PDF-old"})
    connector = ocala.OcalaPermitReportsConnector(http_client=http, page_size=1)
    first = connector.fetch()
    second = connector.fetch(first.checkpoint)
    assert first.has_more and not second.has_more
    assert first.records[0]["source_record_id"] != second.records[0]["source_record_id"]
    pdf[b"%PDF-revised"] = [report()]
    http.bodies[LATEST] = b"%PDF-revised"
    with pytest.raises(InvalidCheckpointError, match="changed"):
        connector.fetch(first.checkpoint)


@pytest.mark.parametrize("checkpoint", [{"offset": 1}, {"offset": True, "manifest_sha256": "a"}])
def test_unbound_checkpoint_rejected_without_fetch(checkpoint):
    http = FakeHttp()
    with pytest.raises(InvalidCheckpointError):
        ocala.OcalaPermitReportsConnector(http_client=http).fetch(checkpoint)
    assert not http.calls


def test_incomplete_qualification_emits_nothing(pdf):
    pdf[b"%PDF-new"] = [report(total=2)]
    with pytest.raises(ConnectorResponseError, match="safe qualification"):
        ocala.OcalaPermitReportsConnector(http_client=FakeHttp()).fetch()


def test_unexpected_parser_fields_fail_closed(pdf, monkeypatch):
    real = ocala.parse_report

    def unsafe(pages):
        result = real(pages)
        permit = result.records[0]
        bad = replace(permit, values={**permit.values, "owner_name": "Synthetic Private Person"})
        return replace(result, records=(bad,))

    monkeypatch.setattr(ocala, "parse_report", unsafe)
    with pytest.raises(ConnectorResponseError) as error:
        ocala.OcalaPermitReportsConnector(http_client=FakeHttp()).fetch()
    assert "Private" not in str(error.value)


def test_pdf_page_limit(pdf):
    pdf[b"%PDF-new"] = [report()] * 101
    with pytest.raises(ConnectorResponseError):
        ocala.OcalaPermitReportsConnector(http_client=FakeHttp()).fetch()


def test_index_and_pdf_byte_limits(pdf, monkeypatch):
    http = FakeHttp()
    monkeypatch.setattr(ocala, "MAX_INDEX_BYTES", 10)
    with pytest.raises(ConnectorResponseError, match="byte budget"):
        ocala.OcalaPermitReportsConnector(http_client=http).fetch()
    monkeypatch.setattr(ocala, "MAX_INDEX_BYTES", 1_000_000)
    monkeypatch.setattr(ocala, "MAX_PDF_BYTES", 4)
    with pytest.raises(ConnectorResponseError, match="oversized"):
        ocala.OcalaPermitReportsConnector(http_client=http).fetch()


def test_403_has_no_bypass_or_document_fallback():
    class Forbidden(FakeHttp):
        def get_bytes(self, url, **kwargs):
            self.calls.append(url)
            raise ConnectorRequestError("GET failed with HTTP 403")

    http = Forbidden()
    with pytest.raises(ConnectorRequestError, match="403"):
        ocala.OcalaPermitReportsConnector(http_client=http).fetch()
    assert http.calls == [ocala.ENDPOINT]


def test_unreviewed_links_and_endpoint_rejected(pdf):
    http = FakeHttp(("https://evil.test/home/showpublisheddocument/1/2",))
    with pytest.raises(ConnectorResponseError, match="No reviewed"):
        ocala.OcalaPermitReportsConnector(http_client=http).fetch()
    assert len(http.calls) == 1
    with pytest.raises(ValueError, match="fixed"):
        ocala.OcalaPermitReportsConnector(endpoint="https://evil.test")


def test_factory_registers_adapter_with_fixed_endpoint_and_bounded_default():
    from app.services.ingestion.connectors.factory import build_connector

    connector = build_connector("ocala_issued_reports", {"endpoint": ocala.ENDPOINT})
    assert isinstance(connector, ocala.OcalaPermitReportsConnector)
    assert connector.page_size == 100
    with pytest.raises(ValueError, match="fixed"):
        build_connector("ocala_issued_reports", {"endpoint": "https://evil.test"})


@pytest.mark.skipif(not os.environ.get("OCALA_REPORT_PDF"), reason="Opt-in local public PDF qualification")
def test_local_pdf_real_reader_and_parser():
    class LocalPdf:
        def get_bytes(self, url, *, max_bytes, headers=None):
            assert url == LATEST
            data = Path(os.environ["OCALA_REPORT_PDF"]).read_bytes()
            assert len(data) <= max_bytes
            return data, {}

    rows, receipt = ocala.OcalaPermitReportsConnector(http_client=LocalPdf())._report(LATEST)
    assert receipt["fully_qualified"] == 1
    assert len(rows) == receipt["declared_total"] == receipt["normalized"]
    assert len({row["source_record_id"] for row in rows}) == len(rows)
    for row in rows:
        assert set(row) <= ocala.SAFE_FIELDS | {"city", "state", "jurisdiction", "source_url", "_report"}
        assert row["_report"]["pdf_sha256"] == receipt["pdf_sha256"]
        assert "approval_stage" not in row
