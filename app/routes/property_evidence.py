"""Private evidence review; no property fact or underwriting promotion."""

import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import get_db
from app.models.property_evidence import PropertyEvidenceClaim
from app.schemas.property_evidence import (
    EvidenceClaimCreate,
    EvidenceClaimResult,
    EvidenceWithdrawal,
    EvidenceWithdrawalResult,
    PropertyEvidenceView,
)
from app.services.property_evidence import (
    MAX_CLAIMS,
    claim_response,
    content_digest,
    evidence_read_session,
    property_or_404,
    view,
)
from app.utils.auth_deps import get_current_user

router = APIRouter(prefix="/property-evidence", tags=["property-evidence"])


def member(response: Response, principal: dict = Depends(get_current_user)):
    response.headers["Cache-Control"] = "no-store"
    if principal.get("is_demo"):
        raise HTTPException(403, "Property evidence is unavailable in the public demo")
    return principal


def editor(principal: dict = Depends(member)):
    if principal["role"] not in {"admin", "editor"}:
        raise HTTPException(403, "Editor or administrator access is required to record evidence")
    return principal


@router.get("/{property_id}", response_model=PropertyEvidenceView)
def get_view(property_id: str, principal: dict = Depends(member), db: Session = Depends(get_db)):
    with evidence_read_session(db, principal["org_id"]) as (read, contract):
        return view(read, principal["org_id"], property_id, contract)


@router.get("/{property_id}/export")
def export_view(
    property_id: str,
    expected_fingerprint: str = Query(..., pattern=r"^[0-9a-f]{64}$"),
    principal: dict = Depends(member),
    db: Session = Depends(get_db),
):
    with evidence_read_session(db, principal["org_id"]) as (read, contract):
        snapshot = view(read, principal["org_id"], property_id, contract)
        if snapshot.snapshot_fingerprint != expected_fingerprint:
            raise HTTPException(409, "Evidence changed. Refresh the view before exporting.")
        content = json.dumps(
            snapshot.model_dump(mode="json"), sort_keys=True, ensure_ascii=False, indent=2
        )
    return Response(
        content,
        media_type="application/json",
        headers={
            "Cache-Control": "no-store",
            "Content-Disposition": f'attachment; filename="property-evidence-{snapshot.property.id}.json"',
        },
    )


@router.post("/{property_id}/claims", response_model=EvidenceClaimResult)
def create_claim(
    property_id: str,
    payload: EvidenceClaimCreate,
    response: Response,
    principal: dict = Depends(editor),
    db: Session = Depends(get_db),
):
    org = principal["org_id"]
    property_or_404(db, org, property_id, lock=True)
    digest = content_digest(payload)
    query = db.query(PropertyEvidenceClaim).filter_by(
        organization_id=org, property_id=property_id, content_sha256=digest
    )
    existing = query.first()
    if existing is not None:
        result = claim_response(existing)
        db.rollback()
        return EvidenceClaimResult(claim=result, created=False)
    count = (
        db.query(PropertyEvidenceClaim)
        .filter_by(organization_id=org, property_id=property_id)
        .count()
    )
    if count >= MAX_CLAIMS:
        db.rollback()
        raise HTTPException(
            409, "This property has reached the 200 retained-claim limit; no evidence was added"
        )
    record = PropertyEvidenceClaim(
        organization_id=org,
        property_id=property_id,
        content_sha256=digest,
        created_by=principal["user_id"],
        **payload.model_dump(),
    )
    db.add(record)
    try:
        db.flush()
        result = claim_response(record)
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = query.first()
        if existing is not None:
            return EvidenceClaimResult(claim=claim_response(existing), created=False)
        raise HTTPException(
            409, "Evidence changed during recording; refresh before retrying"
        ) from None
    response.status_code = 201
    return EvidenceClaimResult(claim=result, created=True)


@router.post("/{property_id}/claims/{claim_id}/withdraw", response_model=EvidenceWithdrawalResult)
def withdraw_claim(
    property_id: str,
    claim_id: str,
    payload: EvidenceWithdrawal,
    principal: dict = Depends(editor),
    db: Session = Depends(get_db),
):
    org = principal["org_id"]
    property_or_404(db, org, property_id, lock=True)
    record = (
        db.query(PropertyEvidenceClaim)
        .filter_by(organization_id=org, property_id=property_id, id=claim_id)
        .with_for_update()
        .first()
    )
    if record is None:
        raise HTTPException(404, "Manual evidence claim not found")
    if record.withdrawn_at is not None:
        result = claim_response(record)
        db.rollback()
        return EvidenceWithdrawalResult(claim=result, changed=False)
    record.withdrawn_at = datetime.now(timezone.utc)
    record.withdrawn_by = principal["user_id"]
    record.withdrawal_reason = payload.reason
    db.flush()
    result = claim_response(record)
    db.commit()
    return EvidenceWithdrawalResult(claim=result, changed=True)
