"""Read-only private property briefs and snapshot-bound exports."""

import json
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.orm import Session

from app.db import get_db
from app.schemas.property_brief import PropertyBrief
from app.services.property_brief import markdown, view
from app.services.property_evidence import evidence_read_session
from app.utils.auth_deps import get_current_user

router = APIRouter(prefix="/property-brief", tags=["property-brief"])


def member(response: Response, principal: dict = Depends(get_current_user)):
    response.headers["Cache-Control"] = "no-store"
    if principal.get("is_demo"):
        raise HTTPException(403, "Property briefs are unavailable in the public demo")
    return principal


@router.get("/{property_id}", response_model=PropertyBrief)
def get_view(property_id: str, principal: dict = Depends(member), db: Session = Depends(get_db)):
    with evidence_read_session(db, principal["org_id"]) as (read, contract):
        return view(read, principal["org_id"], property_id, contract)


@router.get("/{property_id}/export")
def export_view(
    property_id: str,
    expected_fingerprint: str = Query(..., pattern=r"^[0-9a-f]{64}$"),
    format: Literal["markdown", "json"] = "markdown",
    principal: dict = Depends(member),
    db: Session = Depends(get_db),
):
    with evidence_read_session(db, principal["org_id"]) as (read, contract):
        snapshot = view(read, principal["org_id"], property_id, contract)
        if snapshot.snapshot_fingerprint != expected_fingerprint:
            raise HTTPException(409, "Property brief changed. Refresh the brief before exporting.")
        content = (
            markdown(snapshot)
            if format == "markdown"
            else json.dumps(
                snapshot.model_dump(mode="json"), sort_keys=True, ensure_ascii=False, indent=2
            )
        )
    extension = "md" if format == "markdown" else "json"
    return Response(
        content,
        media_type="text/markdown" if format == "markdown" else "application/json",
        headers={
            "Cache-Control": "no-store",
            "Content-Disposition": f'attachment; filename="property-brief.{extension}"',
            "X-Content-Type-Options": "nosniff",
        },
    )
