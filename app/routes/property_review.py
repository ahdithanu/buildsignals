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
