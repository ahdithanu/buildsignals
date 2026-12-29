"""Private property research workflow, independent of underwriting."""

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.orm import Session

from app.db import get_db
from app.models.organization_membership import MemberRole
from app.schemas.property_review import (
    PropertyReviewEnvelope,
    PropertyReviewList,
    PropertyReviewSave,
    ReviewFilter,
)
from app.services.property_review import list_reviews, save_review
from app.utils.auth_deps import get_current_user

router = APIRouter(prefix="/property-review", tags=["property-review"])


def private_member(response: Response, principal: dict = Depends(get_current_user)):
    response.headers["Cache-Control"] = "no-store"
    if principal.get("is_demo"):
        raise HTTPException(403, "Property review is unavailable in the public demo")
    return principal


@router.get("", response_model=PropertyReviewList)
def queue(
    status: ReviewFilter = "all",
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0, le=100000),
    principal: dict = Depends(private_member),
    db: Session = Depends(get_db),
):
    return list_reviews(db, principal["org_id"], status, limit, offset)


@router.put("/{property_id}", response_model=PropertyReviewEnvelope)
def save(
    property_id: str,
    payload: PropertyReviewSave,
    principal: dict = Depends(private_member),
    db: Session = Depends(get_db),
):
    if principal["role"] not in {MemberRole.admin.value, MemberRole.editor.value}:
        raise HTTPException(403, "Editor or administrator access is required to review properties")
    return PropertyReviewEnvelope(review=save_review(db, principal, property_id, payload))


@router.get("/{property_id}/decision-basis")
def decision_basis(
    property_id: str,
    principal: dict = Depends(private_member),
    db: Session = Depends(get_db),
):
    from app.services.property_brief import view
    from app.services.property_decision_history import basis_fingerprint
    from app.services.property_evidence import evidence_read_session

    with evidence_read_session(db, principal["org_id"]) as (read, contract):
        brief = view(read, principal["org_id"], property_id, contract)
        return {
            "basis_fingerprint": basis_fingerprint(brief, principal["org_id"], property_id),
            "brief": brief,
        }


@router.get("/{property_id}/history")
def decision_history(
    property_id: str,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0, le=100000),
    principal: dict = Depends(private_member),
    db: Session = Depends(get_db),
):
    from app.services.property_decision_history import history

    return history(db, principal["org_id"], property_id, limit, offset)


@router.get("/{property_id}/history/{event_id}")
def decision_detail(
    property_id: str,
    event_id: str,
    principal: dict = Depends(private_member),
    db: Session = Depends(get_db),
):
    import json

    from app.services.property_decision_history import event_or_404, summary

    event = event_or_404(db, principal["org_id"], property_id, event_id)
    return {**summary(event).model_dump(mode="json"), "snapshot": json.loads(event.snapshot_json)}


@router.get("/{property_id}/history/{event_id}/export")
def decision_export(
    property_id: str,
    event_id: str,
    format: str = Query("json", pattern="^(json|markdown)$"),
    principal: dict = Depends(private_member),
    db: Session = Depends(get_db),
):
    from app.services.property_decision_history import event_or_404

    event = event_or_404(db, principal["org_id"], property_id, event_id)
    extension, media, content = (
        ("md", "text/markdown", event.snapshot_markdown)
        if format == "markdown"
        else ("json", "application/json", event.snapshot_json)
    )
    return Response(
        content,
        media_type=media,
        headers={
            "Cache-Control": "no-store",
            "X-Snapshot-SHA256": event.snapshot_sha256,
            "X-Content-SHA256": event.markdown_sha256
            if format == "markdown"
            else event.snapshot_sha256,
            "Content-Disposition": f'attachment; filename="property-decision.{extension}"',
        },
    )
