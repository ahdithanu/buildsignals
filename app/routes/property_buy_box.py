"""Private saved criteria for imported properties; independent of underwriting."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import get_db
from app.models.organization_membership import MemberRole
from app.models.property_buy_box import PropertyBuyBox
from app.models.property_intake import PropertyIntakeRecord
from app.schemas.property_buy_box import (
    PropertyBuyBoxEnvelope,
    PropertyBuyBoxResponse,
    PropertyBuyBoxSave,
    PropertyFitItem,
    PropertyFitList,
)
from app.schemas.property_intake import IntakePropertyResponse
from app.services.property_buy_box import evaluate, export_csv
from app.services.property_evidence import lock_research_workspace
from app.utils.auth_deps import get_current_user

router = APIRouter(prefix="/property-buy-box", tags=["property-buy-box"])


def private_member(response: Response, principal: dict = Depends(get_current_user)):
    response.headers["Cache-Control"] = "no-store"
    if principal.get("is_demo"):
        raise HTTPException(403, "Property buy boxes are unavailable in the public demo")
    return principal


def current_box(db, organization_id):
    return db.query(PropertyBuyBox).filter_by(organization_id=organization_id).first()


def envelope(box):
    return PropertyBuyBoxEnvelope(
        buy_box=PropertyBuyBoxResponse.model_validate(box) if box else None
    )


def property_query(db, organization_id):
    return (
        db.query(PropertyIntakeRecord)
        .filter_by(organization_id=organization_id)
        .order_by(PropertyIntakeRecord.created_at.desc(), PropertyIntakeRecord.id)
    )


@router.get("", response_model=PropertyBuyBoxEnvelope)
def get_box(principal: dict = Depends(private_member), db: Session = Depends(get_db)):
    return envelope(current_box(db, principal["org_id"]))


@router.put("", response_model=PropertyBuyBoxEnvelope)
def save_box(
    payload: PropertyBuyBoxSave,
    principal: dict = Depends(private_member),
    db: Session = Depends(get_db),
):
    if principal["role"] not in {MemberRole.admin.value, MemberRole.editor.value}:
        raise HTTPException(
            403, "Editor or administrator access is required to save a property buy box"
        )
    # Serialize criteria changes against decision basis capture, including first save.
    lock_research_workspace(db, principal["org_id"], exclusive=True)
    existing = current_box(db, principal["org_id"])
    values = payload.model_dump(exclude={"expected_version"})
    now = datetime.now(timezone.utc)
    conflict = "The saved buy box changed. Reload it before saving your edits."
    try:
        if payload.expected_version == 0:
            if existing is not None:
                raise HTTPException(409, conflict)
            record = PropertyBuyBox(
                organization_id=principal["org_id"],
                **values,
                version=1,
                created_by=principal["user_id"],
                updated_by=principal["user_id"],
                created_at=now,
                updated_at=now,
            )
            db.add(record)
            db.flush()
            saved = PropertyBuyBoxResponse.model_validate(record)
        else:
            if existing is None:
                raise HTTPException(409, conflict)
            changed = (
                db.query(PropertyBuyBox)
                .filter_by(organization_id=principal["org_id"], version=payload.expected_version)
                .update(
                    {
                        **values,
                        "version": payload.expected_version + 1,
                        "updated_by": principal["user_id"],
                        "updated_at": now,
                    },
                    synchronize_session=False,
                )
            )
            if changed != 1:
                db.rollback()
                raise HTTPException(409, conflict)
            saved = PropertyBuyBoxResponse(
                id=existing.id,
                version=payload.expected_version + 1,
                created_at=existing.created_at,
                updated_at=now,
                **values,
            )
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, conflict) from None
    return PropertyBuyBoxEnvelope(buy_box=saved)


@router.get("/properties", response_model=PropertyFitList)
def properties(
    principal: dict = Depends(private_member),
    db: Session = Depends(get_db),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0, le=100000),
):
    # Load once: all comparisons use this exact criteria version.
    box = current_box(db, principal["org_id"])
    rows = property_query(db, principal["org_id"]).offset(offset).limit(limit + 1).all()
    return PropertyFitList(
        **envelope(box).model_dump(),
        items=[
            PropertyFitItem(
                property=IntakePropertyResponse.model_validate(record), fit=evaluate(record, box)
            )
            for record in rows[:limit]
        ],
        has_more=len(rows) > limit,
        limit=limit,
        offset=offset,
        next_offset=offset + limit if len(rows) > limit else None,
    )


@router.get("/export")
def export_properties(
    principal: dict = Depends(private_member),
    db: Session = Depends(get_db),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0, le=100000),
    expected_version: int | None = Query(None, ge=0, le=2_147_483_647),
):
    box = current_box(db, principal["org_id"])
    if expected_version is not None and expected_version != (box.version if box else 0):
        raise HTTPException(409, "The saved buy box changed. Reload it before exporting.")
    records = property_query(db, principal["org_id"]).offset(offset).limit(limit + 1).all()
    total = db.query(PropertyIntakeRecord).filter_by(organization_id=principal["org_id"]).count()
    return Response(
        export_csv(records[:limit], box),
        media_type="text/csv",
        headers={
            "Content-Disposition": 'attachment; filename="property-buy-box.csv"',
            "Cache-Control": "no-store",
            "X-Exported-Count": str(len(records[:limit])),
            "X-Omitted-Count": str(max(0, total - len(records[:limit]))),
            "X-Has-More": str(len(records) > limit).lower(),
            "X-Next-Offset": str(offset + limit) if len(records) > limit else "",
        },
    )
