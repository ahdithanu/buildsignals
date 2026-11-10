"""Privacy-minimized parsing of Ocala's weekly permit report headers."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from urllib.parse import urlsplit

from app.services.ingestion.normalization import NormalizedPermit, normalize_permit

PERMIT_ID = re.compile(r"[A-Z]{2,6}\d{2}-\d{3,8}")
DATE = re.compile(r"\d{1,2}/\d{1,2}/\d{4}")
MONEY = re.compile(r"\$(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d{2})?")
TYPES = frozenset({
    "COMM BLDG", "RES BLDG", "DEMOLITION", "COMM ELECTRIC", "RES ELECTRIC",
    "FIRE ALARM", "FIRE HOOD", "FIRE SPRINKLER", "FIRE SUPPRESSION",
    "COMM MECHANICAL", "RES MECHANICAL", "COMM PLUMBING", "RES PLUMBING",
    "SWIMMING POOLS", "ROW", "SIGNS", "SITE PERMITS", "TREE REMOVAL",
    "UNDERGROUND UTILITY",
})
SUBTYPES = frozenset({
    "NEW COMMERCIAL", "REPAIR/RENOVATION", "ACCESSORY STRUCTURE", "ROOF",
    "NEW SINGLE FAM RES", "ADDITION", "TEMP STRUCTURE", "LOW VOLTAGE",
    "ELECTRICAL UPGRADE", "PANEL CHANGEOUT", "GENERAL ALARM", "KITCHEN",
    "WET CHEMICAL", "CHANGE OUTS", "ADD SERVICE", "RESIDENTIAL", "FIBER",
    "UTILITY", "FREESTANDING", "WALL", "COMMERCIAL", "UNDERGROUND UTILITY",
})
STATUSES = frozenset({"ISSUED", "ISSUED PENDING NOC", "FINALED", "HOLD", "IN REVIEW"})
WRAPPED_STATUSES = {
    "ISSUED WITH PRIVATE": "PROVIDER",
    "PENDING PRE DEMO": "INSPECTION",
    "ISSUED WITH": "CONDITIONS",
}
FIELDS = {key: key for key in (
    "source_record_id", "permit_number", "permit_type", "permit_subtype",
    "filed_at", "issued_at", "address", "parcel_id", "valuation", "status",
)}


@dataclass(frozen=True)
class Qualification:
    records: tuple[NormalizedPermit, ...]
    counts: dict[str, int]
    window: tuple[str, str]


def official_uri(value: str) -> str:
    parsed = urlsplit(value)
    if (parsed.scheme != "https" or parsed.hostname not in {"ocalafl.gov", "www.ocalafl.gov"}
            or parsed.username or parsed.password or parsed.port not in {None, 443}
            or parsed.fragment):
        raise ValueError("Official Ocala HTTPS source URI required")
    return value


def _date(value: str):
    if not DATE.fullmatch(value):
        raise ValueError("Invalid report date")
    return datetime.strptime(value, "%m/%d/%Y").date()


def _header(identifier, lines, start, end):
    # Never borrow missing header fields from the contact section or next record.
    if "Contact Type" not in lines:
        raise ValueError("Missing contact boundary")
    header = lines[:lines.index("Contact Type")]
    if len(header) < 9:
        raise ValueError("Incomplete permit header")
    # A ROW header may omit both site fields. Monetary/date anchors distinguish
    # that layout without borrowing anything from contact or project lines.
    compact = len(header) > 2 and MONEY.fullmatch(header[1]) and DATE.fullmatch(header[2])
    if compact:
        kind, value, filed, subtype, fee, issued, status = header[:7]
        address, parcel, status_index = None, None, 6
    else:
        kind, address, value, filed, subtype, parcel, fee, issued, status = header[:9]
        status_index = 8
        if address in {"-", "0"}:
            address = None
    if status in WRAPPED_STATUSES:
        suffix = WRAPPED_STATUSES[status]
        if header[status_index + 1:status_index + 2] != [suffix]:
            raise ValueError("Invalid wrapped status")
        status = status + " " + suffix
    elif status not in STATUSES:
        raise ValueError("Unrecognized header schema")
    if kind not in TYPES or subtype.upper() not in SUBTYPES or (compact and kind != "ROW"):
        raise ValueError("Unrecognized header schema")
    if ((address is not None and (
            not re.fullmatch(r"\d+[ A-Za-z0-9.#/'-]{2,150}", address)
            or not re.search(r"[A-Za-z]", address)
            or re.search(r"\d{3}[- .]\d{3}[- .]\d{4}", address)))
            or (parcel is not None and not re.fullmatch(r"\d{4,5}-\d{2,6}(?:-\d{2,3})?", parcel))
            or not MONEY.fullmatch(value) or not MONEY.fullmatch(fee)
            or not MONEY.fullmatch(header[-1])):
        raise ValueError("Invalid header field")
    filed_date, issued_date = _date(filed), _date(issued)
    if not filed_date <= issued_date or not start <= issued_date <= end:
        raise ValueError("Date outside report scope")
    safe = dict(source_record_id=identifier, permit_number=identifier,
                permit_type=kind, permit_subtype=subtype, address=address,
                valuation=Decimal(value.replace("$", "").replace(",", "")),
                parcel_id=parcel, filed_at=filed_date.isoformat(),
                issued_at=issued_date.isoformat(), status=status)
    return normalize_permit(safe, FIELDS)


def parse_report(pages: list[str]) -> Qualification:
    """Return only validated, allowlisted fields; diagnostics contain counts only."""
    lines = [line.strip() for page in pages for line in page.splitlines() if line.strip()]
    positions = [i for i, line in enumerate(lines) if PERMIT_ID.fullmatch(line)]
    prefix = lines[:positions[0]] if positions else lines
    dates = [line for line in prefix if DATE.fullmatch(line)]
    if len(dates) != 2:
        raise ValueError("Report must declare exactly one date window")
    start, end = map(_date, dates)
    if start > end:
        raise ValueError("Invalid report window")
    totals = [i for i, line in enumerate(lines) if line == "Total Number of Permits:"]
    declared = None
    if totals:
        if len(totals) != 1 or totals[0] + 1 >= len(lines) or not lines[totals[0] + 1].isdigit():
            raise ValueError("Invalid declared total")
        declared = int(lines[totals[0] + 1])
    frequency = Counter(lines[i] for i in positions)
    records = []
    unparsed = 0
    for index, position in enumerate(positions):
        identifier = lines[position]
        if frequency[identifier] != 1:
            continue
        stop = positions[index + 1] if index + 1 < len(positions) else len(lines)
        try:
            records.append(_header(identifier, lines[position + 1:stop], start, end))
        except (ValueError, TypeError, OverflowError):
            unparsed += 1
    duplicates = sum(count > 1 for count in frequency.values())
    unparsed += duplicates
    missing = max(0, (declared or 0) - len(frequency))
    counts = dict(pages=len(pages), id_occurrences=len(positions), unique_ids=len(frequency),
                  duplicate_ids=duplicates, normalized=len(records), unparsed=unparsed,
                  declared_total=declared if declared is not None else -1,
                  declared_missing=missing,
                  total_reconciled=int(declared is not None and declared == len(frequency)),
                  fully_qualified=int(declared is not None and declared == len(records)
                                      and not unparsed and not duplicates))
    return Qualification(tuple(records), counts, (start.isoformat(), end.isoformat()))


def qualify_pdf(path: Path, source_url: str):
    official_uri(source_url)
    if path.stat().st_size > 25_000_000:
        raise ValueError("PDF exceeds offline qualification budget")
    from pypdf import PdfReader

    data = path.read_bytes()
    reader = PdfReader(BytesIO(data))
    if reader.is_encrypted or not 1 <= len(reader.pages) <= 100:
        raise ValueError("Unsupported PDF")
    result = parse_report([page.extract_text() or "" for page in reader.pages])
    return {"qualification_only": True, **result.counts,
            "pdf_sha256": hashlib.sha256(data).hexdigest(),
            "source_uri_sha256": hashlib.sha256(source_url.encode()).hexdigest()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf", type=Path, required=True)
    parser.add_argument("--source-url", type=official_uri, required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(qualify_pdf(args.pdf, args.source_url), sort_keys=True))
    except Exception:
        print(json.dumps({"qualification_only": True, "qualification_failed": 1}))
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
