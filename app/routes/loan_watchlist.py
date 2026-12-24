"""Authenticated tenant research records, isolated from underwriting."""

import csv
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import get_db
from app.models.deal import Deal
from app.models.loan_watchlist import WatchlistLoan
from app.models.organization_membership import MemberRole
from app.schemas.loan_watchlist import LoanEvent, LoanInput, LoanReviewUpdate
from app.services.loan_watchlist import identity, present
from app.services.loan_watchlist_csv import encode_csv, parse_csv, parse_row
from app.utils.auth_deps import get_current_user, require_role
from app.utils.org_scope import active_query, get_org_id

router = APIRouter(
    prefix="/loan-watchlist", tags=["loan watchlist"], dependencies=[Depends(get_current_user)]
)
write = [Depends(require_role(MemberRole.admin, MemberRole.editor))]


def query(db):
    return db.query(WatchlistLoan).filter(WatchlistLoan.organization_id == get_org_id())


def checked(payload, db):
    data = payload.model_dump(mode="json")
    if (
        data["deal_id"]
        and not active_query(db.query(Deal), Deal).filter(Deal.id == data["deal_id"]).first()
    ):
        raise ValueError("Linked deal not found in workspace")
    data["state"] = data["state"].upper()
    return data


def save(data, db):
    key = identity(data)
    old = query(db).filter(WatchlistLoan.identity_key == key).first()
    if old:
        if old.record != data:
            raise ValueError(
                "Conflicting record for existing loan identity; no record was overwritten"
            )
        return old, False
    if query(db).count() >= 10000:
        raise ValueError("Watchlist limit of 10000 loans reached")
    row = WatchlistLoan(organization_id=get_org_id(), identity_key=key, record=data)
    db.add(row)
    db.flush()
    return row, True


def response(row, as_of=None):
    return dict(id=row.id, **present(row.record, as_of or date.today()))


@router.get("")
def listing(
    as_of: date | None = None,
    include_inactive: bool = False,
    ohio_pilot: bool = False,
    bucket: Literal["missing", "matured", "due_within_6_months", "6_18_months", "over_18_months"]
    | None = None,
    state: str | None = Query(None, max_length=2),
    county: str | None = Query(None, max_length=100),
    min_units: int | None = Query(None, ge=0),
    max_units: int | None = Query(None, ge=0),
    db: Session = Depends(get_db),
):
    rows = [response(r, as_of) for r in query(db).limit(10001)]
    if len(rows) > 10000:
        raise HTTPException(409, "Watchlist exceeds 10000 record limit")
    rows = [
        r
        for r in rows
        if (include_inactive or r["active"]) and (not bucket or r["bucket"] == bucket)
    ]
    rows = [
        r
        for r in rows
        if (not state or r["state"] == state.upper())
        and (not county or r["county"].casefold() == county.casefold())
        and (min_units is None or r["unit_count"] is not None and r["unit_count"] >= min_units)
        and (max_units is None or r["unit_count"] is not None and r["unit_count"] <= max_units)
    ]
    if ohio_pilot:
        rows = [
            r
            for r in rows
            if r["state"] == "OH"
            and r["unit_count"] is not None
            and 4 <= r["unit_count"] <= 300
            and r["evidence_status"] == "Documented"
            and r["bucket"] == "6_18_months"
        ]
    return sorted(rows, key=lambda r: (r["current_maturity"] or "9999-12-31", r["id"]))


@router.post("", dependencies=write, status_code=201)
def create(payload: LoanInput, db: Session = Depends(get_db)):
    try:
        row, _ = save(checked(payload, db), db)
        db.commit()
    except (ValueError, IntegrityError) as exc:
        db.rollback()
        raise HTTPException(
            409, str(exc) if isinstance(exc, ValueError) else "Concurrent loan identity conflict"
        ) from None
    return response(row)


def get_loan(db, loan_id):
    row = query(db).filter(WatchlistLoan.id == loan_id).with_for_update().first()
    if not row:
        raise HTTPException(404, "Loan not found")
    return row


@router.patch("/{loan_id}", dependencies=write)
def review(loan_id: str, payload: LoanReviewUpdate, db: Session = Depends(get_db)):
    row = get_loan(db, loan_id)
    changes = payload.model_dump(exclude_unset=True)
    if any(v is None for v in changes.values()):
        raise HTTPException(422, "Review fields cannot be null")
    row.record = {**row.record, **changes}
    db.commit()
    return response(row)


@router.post("/{loan_id}/history", dependencies=write)
def history(loan_id: str, payload: LoanEvent, db: Session = Depends(get_db)):
    row = get_loan(db, loan_id)
    data = dict(row.record)
    data["history"] = [*data["history"], payload.model_dump(mode="json")]
    if len(data["history"]) > 200:
        raise HTTPException(422, "History limit reached")
    try:
        LoanInput.model_validate(data)
    except ValidationError:
        raise HTTPException(422, "History conflicts with the current documented maturity") from None
    row.record = data
    db.commit()
    return response(row)


class ImportBody(BaseModel):
    csv: str = Field(max_length=1_000_000)


@router.post("/import", dependencies=write)
def importing(payload: ImportBody, db: Session = Depends(get_db)):
    try:
        rows = parse_csv(payload.csv)
    except (ValueError, csv.Error) as exc:
        raise HTTPException(422, str(exc)) from None
    result = {"imported": 0, "duplicates": 0, "errors": []}
    for number, raw in enumerate(rows, 2):
        try:
            with db.begin_nested():
                _, created = save(checked(parse_row(raw), db), db)
            result["imported" if created else "duplicates"] += 1
        except (ValueError, TypeError, IntegrityError) as exc:
            if isinstance(exc, ValidationError):
                reason = "; ".join(
                    ".".join(map(str, e["loc"])) + ": " + e["msg"] for e in exc.errors()
                )
            elif isinstance(exc, IntegrityError):
                reason = "Concurrent loan identity conflict"
            else:
                reason = str(exc)
            result["errors"].append({"row": number, "reason": reason[:500]})
    db.commit()
    return result


def csv_response(records):
    return Response(
        encode_csv(records),
        media_type="text/csv",
        headers={
            "Content-Disposition": 'attachment; filename="loan-watchlist.csv"',
            "Cache-Control": "no-store",
        },
    )


@router.get("/export")
def export(db: Session = Depends(get_db)):
    records = query(db).order_by(WatchlistLoan.id).limit(10001).all()
    if len(records) > 10000:
        raise HTTPException(409, "Export limit exceeded")
    return csv_response([r.record for r in records])


@router.get("/template")
def template():
    return csv_response([])
