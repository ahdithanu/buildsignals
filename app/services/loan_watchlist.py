"""Date-only evidence policy; never derives loan terms or seller intent."""

import calendar
import hashlib
import json
from datetime import date


def months(value, count):
    index = value.year * 12 + value.month - 1 + count
    year, month = divmod(index, 12)
    if year > 9999:
        return date.max
    return date(year, month + 1, min(value.day, calendar.monthrange(year, month + 1)[1]))


def identity(record):
    fields = [
        "loan_reference",
        "state",
        "county",
        "parcel_id",
        "address",
        "lender",
        "origination_date",
        "document_number",
    ]
    return hashlib.sha256(
        json.dumps([str(record.get(k) or "").strip().casefold() for k in fields]).encode()
    ).hexdigest()


def present(record, as_of):
    result = dict(record)
    current = record.get("maturity_date")
    confirmed = bool(
        record.get("source")
        and record.get("date_checked")
        and record.get("property_match") == "confirmed"
        and record.get("source_status") == "confirmed"
    )
    active = True
    conflict = record.get("documents_conflict", False)
    for event in record.get("history", []):
        verified = event["verified"] and bool(event["source"] and event["date_checked"])
        if verified and event["type"] in ["release", "refinance"]:
            active = False
        if event.get("maturity_date"):
            if verified and event["type"] in ["extension", "modification"]:
                current = event["maturity_date"]
                confirmed = record.get("property_match") == "confirmed"
                conflict = record.get("documents_conflict", False)
            elif event["maturity_date"] != current:
                conflict = True
    status = (
        "Missing" if not current else "Documented" if confirmed and not conflict else "Unconfirmed"
    )
    maturity = date.fromisoformat(current) if current else None
    bucket = (
        "missing"
        if maturity is None
        else "matured"
        if maturity < as_of
        else "due_within_6_months"
        if maturity < months(as_of, 6)
        else "6_18_months"
        if maturity <= months(as_of, 18)
        else "over_18_months"
    )
    result.update(current_maturity=current, evidence_status=status, active=active, bucket=bucket)
    return result
