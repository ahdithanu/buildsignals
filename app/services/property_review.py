"""Tenant-scoped queue reads and optimistic review writes only."""

from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import and_, or_
from sqlalchemy.exc import IntegrityError

from app.models.property_intake import PropertyIntakeRecord
from app.models.property_review import PropertyReview
from app.schemas.property_intake import IntakePropertyResponse
from app.schemas.property_review import (
    PropertyReviewItem,
    PropertyReviewList,
    PropertyReviewResponse,
)

CONFLICT = "This property review changed. Reload the queue before saving your edits."


def list_reviews(db, organization_id, status, limit, offset):
    query = (
        db.query(PropertyIntakeRecord, PropertyReview)
        .outerjoin(
            PropertyReview,
            and_(
                PropertyReview.property_id == PropertyIntakeRecord.id,
                PropertyReview.organization_id == PropertyIntakeRecord.organization_id,
            ),
        )
        .filter(PropertyIntakeRecord.organization_id == organization_id)
    )
    if status == "unreviewed":
        query = query.filter(
            or_(PropertyReview.id.is_(None), PropertyReview.status == "unreviewed")
        )
    elif status != "all":
        query = query.filter(PropertyReview.status == status)
    rows = (
        query.order_by(
            PropertyReview.follow_up_date.asc().nulls_last(),
            PropertyIntakeRecord.created_at.desc(),
            PropertyIntakeRecord.id,
        )
        .offset(offset)
        .limit(limit + 1)
        .all()
    )
    return PropertyReviewList(
        items=[
            PropertyReviewItem(
                property=IntakePropertyResponse.model_validate(record),
                review=PropertyReviewResponse.model_validate(review)
                if review
                else PropertyReviewResponse(),
            )
            for record, review in rows[:limit]
        ],
        has_more=len(rows) > limit,
        limit=limit,
        offset=offset,
        next_offset=offset + limit if len(rows) > limit else None,
    )


def save_review(db, principal, property_id, payload):
    subject = (
        db.query(PropertyIntakeRecord)
        .filter_by(organization_id=principal["org_id"], id=property_id)
        .first()
    )
    if subject is None:
        raise HTTPException(404, "Property not found")
    values = payload.model_dump(exclude={"expected_version"})
    now = datetime.now(timezone.utc)
    try:
        if payload.expected_version == 0:
            record = PropertyReview(
                organization_id=principal["org_id"],
                property_id=property_id,
                **values,
                version=1,
                updated_at=now,
                updated_by=principal["user_id"],
            )
            db.add(record)
            db.flush()
            saved = PropertyReviewResponse.model_validate(record)
        else:
            changed = (
                db.query(PropertyReview)
                .filter_by(
                    organization_id=principal["org_id"],
                    property_id=property_id,
                    version=payload.expected_version,
                )
                .update(
                    {
                        **values,
                        "version": payload.expected_version + 1,
                        "updated_at": now,
                        "updated_by": principal["user_id"],
                    },
                    synchronize_session=False,
                )
            )
            if changed != 1:
                db.rollback()
                raise HTTPException(409, CONFLICT)
            saved = PropertyReviewResponse(
                **values, version=payload.expected_version + 1, updated_at=now
            )
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, CONFLICT) from None
    return saved
