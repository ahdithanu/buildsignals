"""Bounded offline CSV parsing and conservative exact property identity review."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
from datetime import date

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.models.property_intake import PropertyIntakeRecord
from app.schemas.property_intake import IntakePreview, IntakeProperty, IntakeRow, IntakeSummary

HEADERS = (
    "address",
    "city",
    "state",
    "zip_code",
    "county",
    "parcel_id",
    "unit_count",
    "owner_of_record",
    "source_name",
    "source_record_id",
    "source_reference",
    "checked_date",
)
MAX_BYTES = 1_048_576
MAX_ROWS = 500
# USPS state/DC/territory abbreviations; no inferred location or geocoding.
STATES = frozenset(
    "AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY AS GU MP PR VI AA AE AP".split()
)


def digest(value) -> str:
    return hashlib.sha256(
        json.dumps(
            value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str
        ).encode()
    ).hexdigest()


def normalized_text(value: str) -> str:
    return " ".join(value.split())


def identity_keys(data: IntakeProperty) -> tuple[str, str | None]:
    # Preserve punctuation, house numbers and apartment identifiers. No fuzzy match.
    address = digest([data.address.casefold(), data.city.casefold(), data.state])
    parcel = (
        digest([data.state, data.county.casefold(), data.parcel_id.casefold()])
        if data.parcel_id and data.county
        else None
    )
    return address, parcel


def facts(data: IntakeProperty) -> dict:
    result = data.model_dump(mode="json")
    for key, value in result.items():
        if isinstance(value, str) and key not in {"source_reference", "source_record_id"}:
            result[key] = value.casefold()
    return result


def parse(content: bytes) -> list[IntakeRow]:
    if len(content) > MAX_BYTES:
        raise HTTPException(413, "CSV exceeds the 1 MiB limit")
    try:
        decoded = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise HTTPException(422, "CSV must use UTF-8 encoding") from None
    if "\x00" in decoded:
        raise HTTPException(422, "CSV cannot contain NUL characters")
    reader = csv.reader(io.StringIO(decoded, newline=""), strict=True)
    try:
        headers = next(reader)
    except (StopIteration, csv.Error):
        raise HTTPException(422, "CSV requires a header row") from None
    if len(set(headers)) != len(headers) or any(h not in HEADERS for h in headers):
        raise HTTPException(422, "CSV has duplicate or unsupported headers")
    if not {"address", "city", "state"}.issubset(headers):
        raise HTTPException(422, "CSV requires address, city and state headers")
    rows = []
    try:
        while True:
            row_number = reader.line_num + 1
            try:
                cells = next(reader)
            except StopIteration:
                break
            if not cells or not any(cell.strip() for cell in cells):
                continue
            if len(rows) >= MAX_ROWS:
                raise HTTPException(413, "CSV exceeds the 500 data-row limit")
            if len(cells) != len(headers):
                rows.append(
                    IntakeRow(
                        row_number=row_number,
                        status="invalid",
                        messages=["Column count does not match the header"],
                    )
                )
                continue
            values = {
                key: (
                    value.strip()
                    if key in {"source_reference", "source_record_id"}
                    else normalized_text(value)
                )
                or None
                for key, value in zip(headers, cells)
            }
            values["state"] = (values.get("state") or "").upper()
            messages = []
            if values["state"] not in STATES:
                messages.append("state must be a US two-letter state or territory code")
            unit = values.get("unit_count")
            if unit is not None:
                if not re.fullmatch(r"[0-9]+", unit) or len(unit) > 7:
                    messages.append("unit_count must be a whole number from 0 to 1000000")
                else:
                    values["unit_count"] = int(unit)
            checked = values.get("checked_date")
            if checked is not None and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", checked):
                messages.append("checked_date must be YYYY-MM-DD")
            if values.get("source_record_id") and not values.get("source_name"):
                messages.append("source_name is required when source_record_id is supplied")
            if values.get("parcel_id") and not values.get("county"):
                messages.append("county is required when parcel_id is supplied")
            try:
                data = IntakeProperty.model_validate(values)
            except ValidationError as error:
                data = None
                messages.extend(
                    f"{item['loc'][0]}: {item['msg']}" for item in error.errors(include_input=False)
                )
            if data is not None and data.checked_date and data.checked_date > date.today():
                messages.append("checked_date cannot be in the future")
            rows.append(
                IntakeRow(
                    row_number=row_number,
                    status="invalid" if messages else "new",
                    messages=messages,
                    property=data if not messages else None,
                )
            )
    except csv.Error:
        raise HTTPException(422, f"Malformed CSV near line {reader.line_num}") from None
    if not rows:
        raise HTTPException(422, "CSV contains no data rows")
    return rows


def preview(db: Session, organization_id: str, content: bytes) -> IntakePreview:
    rows = parse(content)
    valid = [row for row in rows if row.property is not None]
    keys = {row.row_number: identity_keys(row.property) for row in valid}
    addresses = [key[0] for key in keys.values()]
    parcels = [key[1] for key in keys.values() if key[1]]
    conditions = [PropertyIntakeRecord.address_key.in_(addresses)]
    if parcels:
        conditions.append(PropertyIntakeRecord.parcel_key.in_(parcels))
    existing = (
        db.query(PropertyIntakeRecord)
        .filter(
            PropertyIntakeRecord.organization_id == organization_id,
            or_(*conditions),
        )
        .all()
        if valid
        else []
    )
    by_address = {item.address_key: item for item in existing}
    by_parcel = {item.parcel_key: item for item in existing if item.parcel_key}
    # Connected identity groups ensure a later conflicting row does not let an
    # arbitrary earlier row import. Exact repeats retain first-new/later-duplicate.
    parent = {row.row_number: row.row_number for row in valid}

    def find(number):
        while parent[number] != number:
            parent[number] = parent[parent[number]]
            number = parent[number]
        return number

    seen = {}
    for row in valid:
        address, parcel = keys[row.row_number]
        for key in [("address", address), ("parcel", parcel)]:
            if key[1] is None:
                continue
            if key in seen:
                parent[find(row.row_number)] = find(seen[key])
            else:
                seen[key] = row.row_number
    groups = {}
    for row in valid:
        groups.setdefault(find(row.row_number), []).append(row)
    for group in groups.values():
        group_facts = {digest(facts(row.property)) for row in group}
        matches = {}
        for row in group:
            address, parcel = keys[row.row_number]
            for item in (by_address.get(address), by_parcel.get(parcel)):
                if item is not None:
                    matches[item.id] = item
        if len(group_facts) > 1 or len(matches) > 1:
            for row in group:
                row.status = "conflict"
                row.messages = [
                    "Identity matches conflicting property facts; review all matching rows before importing"
                ]
            continue
        if matches:
            item = next(iter(matches.values()))
            match_facts = facts(IntakeProperty.model_validate(item))
            for row in group:
                row.existing_property_id = item.id
                row.status = "duplicate" if facts(row.property) == match_facts else "conflict"
                row.messages = [
                    "Already saved; existing record will not be changed"
                    if row.status == "duplicate"
                    else "Identity matches an existing property with different facts; existing record will not be changed"
                ]
        else:
            for row in group[1:]:
                row.status = "duplicate"
                row.messages = [
                    f"Repeats CSV row {group[0].row_number}; only the first copy can be imported"
                ]
    counts = {
        status: sum(row.status == status for row in rows)
        for status in ("new", "duplicate", "conflict", "invalid")
    }
    file_sha256 = hashlib.sha256(content).hexdigest()
    fingerprint = digest(
        {
            "version": 1,
            "organization_id": organization_id,
            "file_sha256": file_sha256,
            "rows": [row.model_dump(mode="json") for row in rows],
            "existing": [
                {"id": item.id, "facts": facts(IntakeProperty.model_validate(item))}
                for item in sorted(existing, key=lambda item: item.id)
            ],
        }
    )
    return IntakePreview(
        file_sha256=file_sha256,
        preview_fingerprint=fingerprint,
        rows=rows,
        summary=IntakeSummary(**counts),
    )


def safe_csv_cell(value) -> str:
    text = "" if value is None else str(value)
    # Spreadsheet formulas and leading control characters are not executable exports.
    return (
        "'" + text
        if text.lstrip().startswith(("=", "+", "-", "@")) or text.startswith(("\t", "\r", "\n"))
        else text
    )


def csv_bytes(records=()) -> str:
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(HEADERS)
    for record in records:
        writer.writerow([safe_csv_cell(getattr(record, key)) for key in HEADERS])
    return output.getvalue()
