"""Deterministic research criteria comparisons; no deal or scoring writes."""

import csv
import io

from app.models.property_buy_box import PropertyBuyBox
from app.models.property_intake import PropertyIntakeRecord
from app.schemas.property_buy_box import PropertyFit, PropertyFitCheck
from app.services.property_intake import HEADERS, STATES, safe_csv_cell

METHOD = "property-buy-box-v1"
EXPORT_HEADERS = (
    *HEADERS,
    "evidence_status",
    "independently_verified",
    "buy_box_id",
    "buy_box_name",
    "buy_box_version",
    "buy_box_state",
    "buy_box_county",
    "buy_box_min_units",
    "buy_box_max_units",
    "fit_method",
    "fit_status",
    "state_status",
    "state_explanation",
    "county_status",
    "county_explanation",
    "unit_count_status",
    "unit_count_explanation",
)


def text(value):
    return " ".join(value.split()) if isinstance(value, str) and value.strip() else None


def evaluate(record: PropertyIntakeRecord, box: PropertyBuyBox | None) -> PropertyFit:
    if box is None:
        return PropertyFit(
            status="not_configured", checks=[], buy_box_id=None, buy_box_version=None
        )
    actual_state = text(record.state)
    actual_state = actual_state.upper() if actual_state and actual_state.upper() in STATES else None
    county = text(record.county)
    checks = []
    if box.state is None:
        checks.append(
            PropertyFitCheck(
                criterion="state",
                status="not_applied",
                actual=actual_state,
                expected="Any state",
                explanation="No state criterion is applied.",
            )
        )
    elif actual_state is None:
        checks.append(
            PropertyFitCheck(
                criterion="state",
                status="unknown",
                actual=None,
                expected=box.state,
                explanation=f"State is missing or unusable; cannot compare with {box.state}.",
            )
        )
    else:
        match = actual_state == box.state
        checks.append(
            PropertyFitCheck(
                criterion="state",
                status="match" if match else "excluded",
                actual=actual_state,
                expected=box.state,
                explanation=f"Recorded state {actual_state} {'matches' if match else 'does not match'} {box.state}.",
            )
        )
    if box.county is None:
        checks.append(
            PropertyFitCheck(
                criterion="county",
                status="not_applied",
                actual=county,
                expected="Any county",
                explanation="No county criterion is applied.",
            )
        )
    else:
        expected = f"{box.county}, {box.state}"
        if actual_state is not None and actual_state != box.state:
            status, explanation = (
                "excluded",
                f"County criterion requires {expected}; recorded state is {actual_state}.",
            )
        elif actual_state is None or county is None:
            status, explanation = (
                "unknown",
                f"County/state is missing or unusable; cannot establish a match to {expected}.",
            )
        else:
            match = county.casefold() == box.county.casefold()
            status = "match" if match else "excluded"
            explanation = f"Recorded county {county}, {actual_state} {'matches' if match else 'does not match'} {expected}."
        checks.append(
            PropertyFitCheck(
                criterion="county",
                status=status,
                actual=f"{county}, {actual_state}" if county and actual_state else county,
                expected=expected,
                explanation=explanation,
            )
        )
    units = record.unit_count
    if type(units) is not int or not 0 <= units <= 1_000_000:
        units = None
    if box.min_units is None and box.max_units is None:
        expected, status, explanation = (
            "Any unit count",
            "not_applied",
            "No unit-count criterion is applied.",
        )
    else:
        expected = (
            f"{box.min_units}–{box.max_units} units, inclusive"
            if box.min_units is not None and box.max_units is not None
            else f"At least {box.min_units} units"
            if box.min_units is not None
            else f"At most {box.max_units} units"
        )
        if units is None:
            status, explanation = (
                "unknown",
                f"Unit count is missing or unusable; required range is {expected}.",
            )
        else:
            match = (box.min_units is None or units >= box.min_units) and (
                box.max_units is None or units <= box.max_units
            )
            status = "match" if match else "excluded"
            explanation = (
                f"Recorded unit count {units} {'meets' if match else 'does not meet'} {expected}."
            )
    checks.append(
        PropertyFitCheck(
            criterion="unit_count",
            status=status,
            actual=units,
            expected=expected,
            explanation=explanation,
        )
    )
    overall = (
        "excluded"
        if any(item.status == "excluded" for item in checks)
        else "unknown"
        if any(item.status == "unknown" for item in checks)
        else "fit"
    )
    return PropertyFit(
        status=overall, checks=checks, buy_box_id=box.id, buy_box_version=box.version
    )


def export_csv(records, box):
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(EXPORT_HEADERS)
    for record in records:
        fit = evaluate(record, box)
        values = [getattr(record, key) for key in HEADERS]
        values += [
            "unreviewed",
            "false",
            box.id if box else None,
            box.name if box else None,
            box.version if box else None,
            box.state if box else None,
            box.county if box else None,
            box.min_units if box else None,
            box.max_units if box else None,
            METHOD,
            fit.status,
        ]
        by_criterion = {item.criterion: item for item in fit.checks}
        for criterion in ("state", "county", "unit_count"):
            check = by_criterion.get(criterion)
            values += [
                check.status if check else "not_configured",
                check.explanation if check else "Save a buy box to compare this property.",
            ]
        writer.writerow([safe_csv_cell(value) for value in values])
    return output.getvalue()
