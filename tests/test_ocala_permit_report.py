import json
from dataclasses import asdict

import pytest

from scripts.qualify_ocala_permit_report import official_uri, parse_report, qualify_pdf


def header(identifier="BLD26-1001", *, filed="5/19/2026", issued="11/3/2026",
           kind="COMM BLDG", subtype="NEW COMMERCIAL", address="100 NE10THST"):
    return "\n".join((identifier, kind, address, "$150000", filed, subtype,
                      "12345-000-00", "$1000.00", issued, "ISSUED",
                      "SYNTHETIC PROJECT", "$1000.00", "Contact Type"))


def report(body=None, *, start="11/1/2026", end="11/7/2026", total=1):
    return [f"Permit Report\nCity of Ocala\n{start}\nThrough\n{end}\n"
            + (header() if body is None else body)
            + f"\nTotal Number of Permits:\n{total}\n"]


def test_normalizes_only_safe_header():
    result = parse_report(report())
    assert result.counts["fully_qualified"] == 1
    permit = result.records[0]
    assert permit.source_record_id == "BLD26-1001"
    assert permit.values["permit_type"] == "COMM BLDG"
    assert permit.values["permit_subtype"] == "NEW COMMERCIAL"
    assert str(permit.values["valuation"]) == "150000"
    assert permit.values["issued_at"].date().isoformat() == "2026-11-03"
    assert permit.unmapped == {}
    assert "SYNTHETIC PROJECT" not in str(asdict(result))


def test_contact_pii_and_continuation_pages_never_output():
    pages = report(header() + "\nSynthetic Private Person\n555-123-4567\nsecret@example.test")
    pages.insert(1, "Contact Type\nAnother Private Person\n555-999-1111\nother@example.test")
    result = parse_report(pages)
    serialized = json.dumps(asdict(result), default=str)
    assert result.counts["normalized"] == 1
    for secret in ("Private", "555", "example.test", "Contact Type", "SYNTHETIC PROJECT"):
        assert secret not in serialized


@pytest.mark.parametrize("prefix,kind,subtype", [
    ("ELE", "COMM ELECTRIC", "LOW VOLTAGE"),
    ("TRE", "TREE REMOVAL", "COMMERCIAL"),
    ("FSUP", "FIRE SUPPRESSION", "WET CHEMICAL"),
    ("HAR", "RES MECHANICAL", "CHANGE OUTS"),
    ("UBLD", "UNDERGROUND UTILITY", "UTILITY"),
    ("SITE", "SITE PERMITS", "COMMERCIAL"),
])
def test_multiple_prefixes(prefix, kind, subtype):
    result = parse_report(report(header(f"{prefix}26-1234", kind=kind, subtype=subtype)))
    assert result.counts["normalized"] == 1


@pytest.mark.parametrize("kwargs", [
    {"filed": "2/30/2026"}, {"issued": "11/31/2026"},
    {"issued": "10/31/2026"}, {"filed": "11/4/2026"},
    {"kind": "UNKNOWN"}, {"subtype": "Synthetic Private Person"},
    {"address": "secret@example.test"},
    {"address": "555-123-4567"}, {"address": "555-123-4567 Phone"},
])
def test_invalid_headers_count_unparsed(kwargs):
    result = parse_report(report(header(**kwargs)))
    assert result.counts["normalized"] == 0
    assert result.counts["unparsed"] == 1
    assert result.counts["fully_qualified"] == 0


def test_contact_boundary_is_mandatory_and_never_supplies_missing_fields():
    for body in (header().replace("\nContact Type", ""),
                 "BLD26-1001\nCOMM BLDG\nContact Type\n" + header().split("\n", 2)[2]):
        result = parse_report(report(body))
        assert not result.records
        assert result.counts["unparsed"] == 1


def test_duplicate_ids_rejected_not_double_counted():
    result = parse_report(report(header() + "\n" + header(), total=2))
    assert result.counts["unique_ids"] == 1
    assert result.counts["duplicate_ids"] == result.counts["unparsed"] == 1
    assert result.counts["normalized"] == 0
    assert result.counts["fully_qualified"] == 0


@pytest.mark.parametrize("status", [
    "ISSUED WITH PRIVATE\nPROVIDER", "PENDING PRE DEMO\nINSPECTION",
    "ISSUED WITH\nCONDITIONS", "HOLD", "IN REVIEW",
])
def test_preserves_actual_status_not_report_title(status):
    result = parse_report(report(header().replace("\nISSUED\n", f"\n{status}\n")))
    assert result.counts["fully_qualified"] == 1
    assert result.records[0].values["status"] == status.replace("\n", " ")
    assert "approval_stage" not in result.records[0].values


@pytest.mark.parametrize("subtype", ["New Commercial", "Underground Utility"])
def test_subtype_case_is_validated_but_source_case_preserved(subtype):
    result = parse_report(report(header(subtype=subtype)))
    assert result.counts["fully_qualified"] == 1
    assert result.records[0].values["permit_subtype"] == subtype


@pytest.mark.parametrize("marker", ["0", "-"])
def test_missing_site_address_remains_unknown(marker):
    result = parse_report(report(header(address=marker)))
    assert result.counts["fully_qualified"] == 1
    assert result.records[0].values.get("address") is None
    assert result.records[0].values["parcel_id"] == "12345-000-00"


def test_row_missing_site_fields_has_stable_identity_not_invented_location():
    body = "\n".join(("ROW26-1001", "ROW", "$1000.00", "9/1/2026",
                       "FIBER", "$0.00", "11/6/2026", "ISSUED WITH",
                       "CONDITIONS", "$0.00", "Contact Type", "Private Person"))
    result = parse_report(report(body))
    assert result.counts["fully_qualified"] == 1
    assert result.records[0].values.get("address") is None
    assert result.records[0].values.get("parcel_id") is None
    assert result.records[0].source_record_id == "ROW26-1001"


def test_wrapped_status_cannot_consume_arbitrary_project_text():
    body = header().replace("\nISSUED\nSYNTHETIC PROJECT", "\nISSUED WITH\nPrivate Person")
    assert parse_report(report(body)).counts["unparsed"] == 1


def test_declared_total_detects_missed_ids():
    result = parse_report(report(total=116))
    assert result.counts["normalized"] == 1
    assert result.counts["declared_missing"] == 115
    assert result.counts["total_reconciled"] == result.counts["fully_qualified"] == 0


def test_different_windows_use_report_scope_not_hardcoded_week():
    result = parse_report(report(header(issued="12/3/2026"), start="12/1/2026", end="12/7/2026"))
    assert result.window == ("2026-12-01", "2026-12-07")
    assert result.counts["normalized"] == 1
    assert parse_report(report(header(issued="12/3/2026"))).counts["unparsed"] == 1
    with pytest.raises(ValueError):
        parse_report(report(start="11/8/2026"))


@pytest.mark.parametrize("url", [
    "http://www.ocalafl.gov/reports", "https://ocalafl.gov.evil.test/reports",
    "https://user:password@www.ocalafl.gov/reports", "https://example.test/report.pdf",
])
def test_official_uri_only(url):
    with pytest.raises(ValueError):
        official_uri(url)


def test_pdf_qualification_returns_counts_hashes_only(tmp_path, monkeypatch):
    import pypdf

    class Page:
        def extract_text(self):
            return report(header() + "\nSynthetic Private Person\nsecret@example.test")[0]

    class Reader:
        is_encrypted = False
        pages = [Page()]

    monkeypatch.setattr(pypdf, "PdfReader", lambda path: Reader())
    path = tmp_path / "synthetic.pdf"
    path.write_bytes(b"synthetic fixture bytes")
    result = qualify_pdf(path, "https://www.ocalafl.gov/reports")
    assert result["qualification_only"] is True
    assert len(result["pdf_sha256"]) == 64
    assert all(isinstance(v, (int, bool)) or key.endswith("sha256") for key, v in result.items())
    serialized = json.dumps(result)
    assert "Private" not in serialized and "example.test" not in serialized
