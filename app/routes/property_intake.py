"""Authenticated, manual property-list intake; never fetches a source."""

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import get_db
from app.models.organization_membership import MemberRole
from app.models.property_intake import PropertyIntakeRecord
from app.schemas.property_intake import (
    IntakeCommit,
    IntakeList,
    IntakePreview,
    IntakePropertyResponse,
)
from app.services.property_intake import MAX_BYTES, csv_bytes, identity_keys, preview
from app.utils.auth_deps import get_current_user

router = APIRouter(prefix="/property-intake", tags=["property-intake"])


def private_member(response: Response, principal: dict = Depends(get_current_user)):
    response.headers["Cache-Control"] = "no-store"
    if principal.get("is_demo"):
        raise HTTPException(403, "Property intake is unavailable in the public demo")
    return principal


async def read_csv(file: UploadFile) -> bytes:
    try:
        content = await file.read(MAX_BYTES + 1)
        if len(content) > MAX_BYTES:
            raise HTTPException(413, "CSV exceeds the 1 MiB limit")
        return content
    finally:
        await file.close()


@router.get("", response_model=IntakeList)
def list_properties(
    principal: dict = Depends(private_member),
    db: Session = Depends(get_db),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0, le=100000),
):
    records = (
        db.query(PropertyIntakeRecord)
        .filter_by(organization_id=principal["org_id"])
        .order_by(
            PropertyIntakeRecord.created_at.desc(),
            PropertyIntakeRecord.id,
        )
        .offset(offset)
        .limit(limit + 1)
        .all()
    )
    return IntakeList(
        items=[IntakePropertyResponse.model_validate(item) for item in records[:limit]],
        has_more=len(records) > limit,
        limit=limit,
        offset=offset,
        next_offset=offset + limit if len(records) > limit else None,
    )


@router.get("/template")
def template(principal: dict = Depends(private_member)):
    return Response(
        csv_bytes(),
        media_type="text/csv",
        headers={
            "Content-Disposition": 'attachment; filename="property-intake-template.csv"',
            "Cache-Control": "no-store",
        },
    )


@router.get("/export")
def export_properties(
    principal: dict = Depends(private_member),
    db: Session = Depends(get_db),
    limit: int = Query(500, ge=1, le=500),
    offset: int = Query(0, ge=0, le=100000),
):
    records = (
        db.query(PropertyIntakeRecord)
        .filter_by(organization_id=principal["org_id"])
        .order_by(
            PropertyIntakeRecord.created_at.desc(),
            PropertyIntakeRecord.id,
        )
        .offset(offset)
        .limit(limit + 1)
        .all()
    )
    total = db.query(PropertyIntakeRecord).filter_by(organization_id=principal["org_id"]).count()
    return Response(
        csv_bytes(records[:limit]),
        media_type="text/csv",
        headers={
            "Content-Disposition": 'attachment; filename="property-intake.csv"',
            "Cache-Control": "no-store",
            "X-Has-More": str(len(records) > limit).lower(),
            "X-Exported-Count": str(len(records[:limit])),
            "X-Omitted-Count": str(max(0, total - len(records[:limit]))),
            "X-Next-Offset": str(offset + limit) if len(records) > limit else "",
        },
    )


@router.post("/preview", response_model=IntakePreview)
async def preview_properties(
    file: UploadFile = File(...),
    principal: dict = Depends(private_member),
    db: Session = Depends(get_db),
):
    return preview(db, principal["org_id"], await read_csv(file))


@router.post("/commit", response_model=IntakeCommit)
async def commit_properties(
    file: UploadFile = File(...),
    preview_fingerprint: str = Form(..., min_length=64, max_length=64),
    principal: dict = Depends(private_member),
    db: Session = Depends(get_db),
):
    if principal["role"] not in {MemberRole.admin.value, MemberRole.editor.value}:
        raise HTTPException(403, "Editor or administrator access is required to import properties")
    result = preview(db, principal["org_id"], await read_csv(file))
    if result.preview_fingerprint != preview_fingerprint:
        raise HTTPException(
            409,
            "Preview is stale or belongs to another workspace/file. Preview again before importing.",
        )
    imported = 0
    for row in result.rows:
        if row.status != "new":
            continue
        data = row.property
        address_key, parcel_key = identity_keys(data)
        db.add(
            PropertyIntakeRecord(
                organization_id=principal["org_id"],
                author_id=principal["user_id"],
                address_key=address_key,
                parcel_key=parcel_key,
                **data.model_dump(),
            )
        )
        imported += 1
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            409, "Property list changed during import. Preview again; no rows were imported."
        ) from None
    return IntakeCommit(**result.model_dump(), imported=imported)


@router.get("/{property_id}", response_model=IntakePropertyResponse)
def property_detail(
    property_id: str, principal: dict = Depends(private_member), db: Session = Depends(get_db)
):
    record = (
        db.query(PropertyIntakeRecord)
        .filter_by(id=property_id, organization_id=principal["org_id"])
        .first()
    )
    if not record:
        raise HTTPException(404, "Property not found")
    return record
