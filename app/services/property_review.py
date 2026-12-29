"""Tenant-scoped queue reads and optimistic review writes only."""

from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import and_, or_
from sqlalchemy.exc import IntegrityError, OperationalError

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
    from app.services.property_decision_history import (
        STALE_BASIS,
        basis_fingerprint,
        existing_request,
        locked_basis,
        replay_review,
        request_identity,
        store_event,
    )

    org = principal["org_id"]
    capture = payload.decision_capture
    request_hash = request_identity(payload, principal["user_id"])
    try:
        if capture:
            prior = existing_request(db, org, property_id, capture.idempotency_key, request_hash)
            if prior is not None:
                saved = replay_review(prior)
                db.rollback()
                return saved
        basis = locked_basis(db, org, property_id)
        if capture:
            prior = existing_request(db, org, property_id, capture.idempotency_key, request_hash)
            if prior is not None:
                saved = replay_review(prior)
                db.rollback()
                return saved
            if basis_fingerprint(basis, org, property_id) != capture.expected_basis_fingerprint:
                raise HTTPException(409, STALE_BASIS)
        values = payload.model_dump(exclude={"expected_version", "decision_capture"})
        now = datetime.now(timezone.utc)
        if payload.expected_version == 0:
            record = PropertyReview(
                organization_id=org,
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
                    organization_id=org, property_id=property_id, version=payload.expected_version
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
                raise HTTPException(409, CONFLICT)
            saved = PropertyReviewResponse(
                **values, version=payload.expected_version + 1, updated_at=now
            )
        store_event(db, principal, property_id, payload, saved, basis, request_hash)
        db.commit()
        return saved
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, CONFLICT) from None
    except OperationalError as error:
        db.rollback()
        code = getattr(error.orig, "pgcode", None)
        if code in {"40001", "40P01", "55P03"} or "locked" in str(error.orig).lower():
            raise HTTPException(409, CONFLICT) from None
        raise
    except Exception:
        db.rollback()
        raise
