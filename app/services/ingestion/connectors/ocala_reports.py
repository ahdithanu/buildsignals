"""Bounded retrieval of qualified, contact-free Ocala issued-permit headers."""
from __future__ import annotations

import hashlib
import json
import re
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO

from app.services.ingestion.ocala_reports import parse_report

from .base import (
    BaseConnector,
    Checkpoint,
    ConnectorResponseError,
    FetchEnvelope,
    HttpClient,
    InvalidCheckpointError,
    RetryingHttpClient,
    checkpoint_offset,
)
from .html_document_index import HTMLDocumentIndexConnector

ENDPOINT = "https://www.ocalafl.gov/government/city-departments-a-h/growth-management/building/permit-reports"
PDF_PATTERN = r"^https://www\.ocalafl\.gov/home/showpublisheddocument/\d+/\d+$"
MAX_PDF_BYTES = 25_000_000
MAX_INDEX_BYTES = 1_000_000
SAFE_FIELDS = frozenset({
    "source_record_id", "permit_number", "permit_type", "permit_subtype", "filed_at",
    "issued_at", "address", "parcel_id", "valuation", "status",
})
COUNT_FIELDS = frozenset({
    "id_occurrences", "unique_ids", "duplicate_ids", "normalized", "unparsed",
    "declared_total", "declared_missing", "total_reconciled", "fully_qualified",
})


class _BoundedIndex(HTMLDocumentIndexConnector):
    def _fetch_index_text(self, page_url):
        body, _ = self.http_client.get_bytes(
            page_url, max_bytes=MAX_INDEX_BYTES, headers=self.headers)
        if len(body) > MAX_INDEX_BYTES:
            raise ConnectorResponseError("Ocala index exceeds byte budget")
        try:
            return body.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise ConnectorResponseError("Invalid Ocala index encoding") from None


class OcalaPermitReportsConnector(BaseConnector):
    source_name = "ocala_issued_reports"

    def __init__(self, endpoint: str = ENDPOINT, *, page_size: int = 250,
                 timeout: float = 30, max_retries: int = 1,
                 http_client: HttpClient | None = None):
        if endpoint != ENDPOINT:
            raise ValueError("Ocala reports endpoint is fixed")
        if type(page_size) is not int or not 1 <= page_size <= 500:
            raise ValueError("page_size must be between 1 and 500")
        super().__init__(page_size=page_size)
        self.http_client = http_client or RetryingHttpClient(
            timeout=timeout, max_retries=max_retries,
            allowed_hosts=frozenset({"www.ocalafl.gov"}))

    def _documents(self):
        index = _BoundedIndex(
            ENDPOINT, href_pattern=PDF_PATTERN,
            text_pattern=r"^\s*PR\s+20\d{2}\s+\d{1,2}\s*-\s*\d{1,2}\s*$",
            max_pages=1, max_records=500, page_size=500,
            http_client=self.http_client)
        documents = list(index.fetch().records)
        # Published-document revision ticks provide deterministic latest-first ordering.
        documents.sort(key=lambda row: (int(row["url"].rsplit("/", 1)[1]), row["url"]), reverse=True)
        if not documents:
            raise ConnectorResponseError("No reviewed Ocala report links found")
        return documents[:2]

    def _report(self, url):
        if not re.fullmatch(PDF_PATTERN, url):
            raise ConnectorResponseError("Unexpected Ocala document URL")
        data, _ = self.http_client.get_bytes(
            url, max_bytes=MAX_PDF_BYTES, headers={"Accept": "application/pdf"})
        if len(data) > MAX_PDF_BYTES or not data.startswith(b"%PDF-"):
            raise ConnectorResponseError("Invalid or oversized Ocala PDF")
        try:
            from pypdf import PdfReader

            reader = PdfReader(BytesIO(data))
            if reader.is_encrypted or not 1 <= len(reader.pages) <= 100:
                raise ValueError("Unsupported PDF")
            report = parse_report([page.extract_text() or "" for page in reader.pages])
            window = [date.fromisoformat(value).isoformat() for value in report.window]
            if len(window) != 2 or window[0] > window[1]:
                raise ValueError("Invalid report window")
            digest = hashlib.sha256(data).hexdigest()
            counts = {key: value for key, value in report.counts.items() if key in COUNT_FIELDS}
            if (any(type(value) is not int for value in counts.values())
                    or counts.get("fully_qualified") != 1
                    or counts.get("normalized") != len(report.records)
                    or counts.get("declared_total") != len(report.records)
                    or counts.get("unparsed") != 0 or counts.get("duplicate_ids") != 0):
                raise ValueError("Incomplete qualification")
            rows = []
            for permit in report.records:
                if permit.unmapped or set(permit.values) - SAFE_FIELDS:
                    raise ValueError("Unexpected normalized fields")
                safe = {}
                for key, value in permit.values.items():
                    if isinstance(value, (date, datetime)):
                        value = value.isoformat()
                    elif isinstance(value, Decimal):
                        value = str(value)
                    if value is not None and not isinstance(value, (str, int, float)):
                        raise ValueError("Unexpected normalized value")
                    safe[key] = value
                safe.update(source_url=url, city="Ocala", state="FL", jurisdiction="Ocala, FL",
                            _report={"pdf_sha256": digest, "report_window": window,
                                     "source_url": url})
                rows.append(safe)
        except Exception:
            # Extraction exceptions may include private PDF text. Never propagate it.
            raise ConnectorResponseError("Ocala report failed safe qualification") from None
        return rows, {"pdf_sha256": hashlib.sha256(data).hexdigest(),
                      "source_uri_sha256": hashlib.sha256(url.encode()).hexdigest(), **counts}

    def fetch(self, checkpoint: Checkpoint | None = None) -> FetchEnvelope:
        offset = checkpoint_offset(checkpoint)
        if checkpoint is not None and (set(checkpoint) != {"offset", "manifest_sha256"}
                or not isinstance(checkpoint.get("manifest_sha256"), str)):
            raise InvalidCheckpointError("Ocala checkpoint requires a bound manifest")
        records, receipts = {}, []
        for document in self._documents():
            rows, receipt = self._report(document["url"])
            receipts.append(receipt)
            for row in rows:
                # Overlap is expected; the latest published report wins for a permit ID.
                records.setdefault(row["source_record_id"], row)
        ordered = [records[key] for key in sorted(records)]
        manifest = hashlib.sha256(json.dumps(
            [receipts, ordered], sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        if checkpoint is not None and checkpoint["manifest_sha256"] != manifest:
            raise InvalidCheckpointError("Ocala report set changed; restart refresh")
        if offset > len(ordered):
            raise InvalidCheckpointError("Ocala offset exceeds qualified record count")
        page = tuple(ordered[offset:offset + self.page_size])
        next_offset = offset + len(page)
        more = next_offset < len(ordered)
        return FetchEnvelope(
            source=self.source_name, records=page, has_more=more,
            checkpoint={"offset": next_offset, "manifest_sha256": manifest} if more else None,
            metadata={"manifest_sha256": manifest, "index_pages_fetched": 1,
                      "documents_fetched": len(receipts), "qualified_records": len(ordered),
                      "reports": receipts})
