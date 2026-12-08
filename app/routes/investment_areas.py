from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.orm import Session

from app.db import get_db
from app.models.organization_membership import MemberRole
from app.schemas.permit_activity_scores import PermitActivityScoresResponse
from app.services.investment_areas import investment_area
from app.services.permit_activity_scores import get_permit_activity_scores
from app.utils.auth_deps import require_role_strict

router = APIRouter(tags=["investment-areas"])
read_access = require_role_strict(MemberRole.admin, MemberRole.editor, MemberRole.viewer)


@router.get("/permit-activity-scores", response_model=PermitActivityScoresResponse,
            dependencies=[Depends(read_access)])
def list_permit_activity_scores(
    response: Response, state: str | None = None,
    limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0, le=100000),
    db: Session = Depends(get_db),
):
    response.headers["Cache-Control"] = "no-store"
    response.headers["Vary"] = "Authorization, Cookie"
    try:
        return get_permit_activity_scores(db, state=state, limit=limit, offset=offset)
    except ValueError:
        raise HTTPException(422, "Invalid activity-score filters",
                            headers={"Cache-Control": "no-store"}) from None


@router.get("/investment-areas", dependencies=[Depends(read_access)])
def get_investment_area(response: Response, cbsa: str = Query(..., pattern=r"^\d{5}$"), db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "no-store"
    response.headers["Vary"] = "Authorization, Cookie"
    try:
        return investment_area(db, cbsa)
    except LookupError:
        raise HTTPException(404, "Metro has insufficient aligned input data",
                            headers={"Cache-Control": "no-store"}) from None
    except (RuntimeError, ValueError):
        raise HTTPException(503, "Investment-area inputs are temporarily unavailable",
                            headers={"Retry-After": "60", "Cache-Control": "no-store"}) from None
