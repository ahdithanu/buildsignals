from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.db import get_db
from app.models.deal import Deal
from app.models.organization_membership import MemberRole
from app.services.pipeline_service import move_deal_stage
from app.utils.auth_deps import require_role
from app.utils.org_scope import active_query

router = APIRouter(tags=["pipeline"])


# ── Schemas ────────────────────────────────────────────────────────────────

class MoveStageRequest(BaseModel):
    stage: str = Field(..., min_length=1)
    # Accepted for older clients and ignored: who moved the deal comes from the
    # session, not the request body.
    changed_by: Optional[str] = None


class PipelineEventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    deal_id: str
    from_stage: str
    to_stage: str
    changed_by: Optional[str] = None
    created_at: datetime


# ── POST /deals/{deal_id}/move-stage ──────────────────────────────────────

@router.post(
    "/deals/{deal_id}/move-stage",
    response_model=PipelineEventResponse,
)
def move_stage(
    deal_id: str,
    payload: MoveStageRequest,
    principal: Optional[dict] = Depends(require_role(MemberRole.admin, MemberRole.editor)),
    db: Session = Depends(get_db),
):
    deal = active_query(db.query(Deal), Deal).filter(Deal.id == deal_id).first()
    if not deal:
        raise HTTPException(status_code=404, detail="Deal not found.")

    user = principal["user"] if principal else None
    event = move_deal_stage(
        db,
        deal,
        payload.stage,
        changed_by=user.email if user else "system",
        actor_id=user.id if user else None,
    )
    db.commit()
    db.refresh(event)
    return event
