"""Bounded, reversible CSV for manually supplied research records only."""

import csv
import io
import json

from app.schemas.loan_watchlist import LoanInput

FIELDS = list(LoanInput.model_fields)
NULLABLE = {
    "unit_count",
    "deal_id",
    "origination_date",
    "maturity_date",
    "balance",
    "balance_date",
    "date_checked",
}


def parse_csv(value):
    if len(value.encode("utf-8")) > 1_000_000:
        raise ValueError("CSV exceeds 1 MB")
    reader = csv.DictReader(io.StringIO(value.lstrip("\ufeff")), strict=True)
    if (
        not reader.fieldnames
        or len(reader.fieldnames) != len(FIELDS)
        or set(reader.fieldnames) != set(FIELDS)
    ):
        raise ValueError("CSV headers must match the downloaded template")
    try:
        rows = list(reader)
    except csv.Error:
        raise ValueError(f"CSV row {reader.line_num}: invalid quoting or field size") from None
    if len(rows) > 1000:
        raise ValueError("Maximum 1000 rows")
    return rows


def parse_row(raw):
    if None in raw or any(v is None for v in raw.values()):
        raise ValueError("Column count does not match the template")
    # Export prefixes spreadsheet control characters, including existing apostrophes.
    data = {k: v[1:] if v.startswith("'") else v for k, v in raw.items()}
    for key in NULLABLE:
        data[key] = data[key] or None
    data["history"] = json.loads(data["history"] or "[]")
    data["documents_conflict"] = data["documents_conflict"] or False
    return LoanInput.model_validate(data)


def encode_csv(records):
    out = io.StringIO(newline="")
    writer = csv.DictWriter(out, fieldnames=FIELDS)
    writer.writeheader()
    for record in records:
        row = dict(record)
        row["history"] = json.dumps(row["history"])
        for key, value in row.items():
            text = str(value) if value is not None else ""
            if (
                text.startswith("'")
                or text.lstrip().startswith(("=", "+", "-", "@"))
                or text.startswith(("\t", "\r", "\n"))
            ):
                row[key] = "'" + text
        writer.writerow(row)
    return out.getvalue()
