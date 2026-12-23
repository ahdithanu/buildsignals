"""Bounded current permit-match projection, not a canonical corporate-event ledger.

Reuses retained provenance and permit lifecycle events. No source acquisition,
mutation, opening inference or historical known-then reconstruction occurs here.
"""

import math
import os
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from pydantic import AwareDatetime
from sqlalchemy.orm import Session

from app.db import get_db
from app.models.brand import BrandProfile, PermitBrandMatch
from app.models.ingestion import PermitEvent, PermitRecord, RawSourceRecord
from app.models.organization_membership import MemberRole
from app.schemas.commercial import CommercialCompany, CommercialEventDetail, CommercialEventPage
from app.utils.auth_deps import get_current_user, require_role
from app.utils.org_scope import get_current_context

DEFAULT_COMPANIES = ("starbucks", "whole_foods", "costco", "trader_joes", "chick_fil_a")


def enabled():
    if os.environ.get("COMMERCIAL_EXPANSION_ENABLED", "").lower() != "true":
        raise HTTPException(404, "Commercial evidence is not enabled")


def authenticated(principal=Depends(get_current_user)):
    if not get_current_context().org_id or get_current_context().org_id != principal["org_id"]:
        raise HTTPException(403, "Tenant context does not match authenticated membership")


router = APIRouter(
    prefix="/commercial-events",
    tags=["commercial evidence"],
    dependencies=[
        Depends(enabled),
        Depends(authenticated),
        Depends(require_role(MemberRole.admin, MemberRole.editor, MemberRole.viewer)),
    ],
)


def company_keys():
    """Catalog keys are operator configurable; no new company model or code required."""
    return tuple(
        x.strip()
        for x in os.environ.get(
            "COMMERCIAL_EXPANSION_COMPANY_KEYS", ",".join(DEFAULT_COMPANIES)
        ).split(",")
        if x.strip()
    )[:100]


def safe_url(value):
    try:
        parsed = urlsplit(value or "")
        return (
            value
            if parsed.scheme in ("http", "https")
            and parsed.hostname
            and not parsed.username
            and not parsed.password
            else None
        )
    except ValueError:
        return None


def base_query(db):
    org = get_current_context().org_id
    return (
        db.query(PermitBrandMatch, BrandProfile, PermitRecord, RawSourceRecord)
        .join(BrandProfile, PermitBrandMatch.brand_id == BrandProfile.id)
        .join(PermitRecord, PermitBrandMatch.permit_id == PermitRecord.id)
        .join(RawSourceRecord, PermitBrandMatch.latest_raw_record_id == RawSourceRecord.id)
        .filter(
            PermitBrandMatch.organization_id == org,
            BrandProfile.organization_id == org,
            PermitRecord.organization_id == org,
            RawSourceRecord.organization_id == org,
            PermitBrandMatch.latest_raw_record_id == PermitRecord.latest_raw_record_id,
            RawSourceRecord.record_type == "permit",
            RawSourceRecord.source_id == PermitRecord.source_id,
            RawSourceRecord.external_record_id == PermitRecord.external_record_id,
            PermitRecord.is_active.is_(True),
            BrandProfile.is_active.is_(True),
            BrandProfile.key.in_(company_keys()),
            PermitBrandMatch.review_status.in_(["candidate", "confirmed"]),
            PermitBrandMatch.confidence.between(0, 1),
        )
    )


def serialize(row):
    match, brand, permit, raw = row
    lat, lon = permit.latitude, permit.longitude
    located = (
        lat is not None
        and lon is not None
        and math.isfinite(lat)
        and math.isfinite(lon)
        and -90 <= lat <= 90
        and -180 <= lon <= 180
    )
    return dict(
        id=match.id,
        company_id=brand.id,
        company_name=brand.name,
        category=brand.category,
        event_type="building_permit",
        development_status=permit.approval_stage,
        verification_status="inferred" if match.review_status == "confirmed" else "unverified",
        confidence=match.confidence,
        address=permit.address,
        state=permit.state,
        city=permit.city,
        latitude=lat if located else None,
        longitude=lon if located else None,
        source_url=safe_url(permit.source_url),
        source_record_id=raw.id,
        source_id=raw.source_id,
        observed_at=raw.received_at,
        description=permit.description,
        opening_date=None,
        investment_value=None,
        source_publication_date=None,
        historical_known_then=False,
        limitations=[
            "A company match does not confirm a new location or opening.",
            "Current canonical fields are not a historical point-in-time reconstruction.",
        ],
    )


@router.get("/companies", response_model=list[CommercialCompany])
def companies(db: Session = Depends(get_db)):
    rows = (
        db.query(BrandProfile)
        .filter(
            BrandProfile.organization_id == get_current_context().org_id,
            BrandProfile.is_active.is_(True),
            BrandProfile.key.in_(company_keys()),
        )
        .order_by(BrandProfile.name)
        .limit(100)
        .all()
    )
    return [dict(id=x.id, key=x.key, name=x.name) for x in rows]


@router.get("", response_model=CommercialEventPage)
def events(
    brand_id: str | None = Query(None, max_length=36),
    verification_status: str | None = Query(None, pattern="^(unverified|inferred)$"),
    development_status: str | None = Query(None, max_length=32),
    event_type: str | None = Query(None, pattern="^building_permit$"),
    observed_after: AwareDatetime | None = None,
    observed_before: AwareDatetime | None = None,
    min_confidence: float = Query(0, ge=0, le=1),
    limit: int = Query(100, ge=1, le=200),
    offset: int = Query(0, ge=0, le=10000),
    db: Session = Depends(get_db),
):
    if observed_after and observed_before and observed_after > observed_before:
        raise HTTPException(422, "Invalid observation window")
    q = base_query(db).filter(PermitBrandMatch.confidence >= min_confidence)
    if brand_id:
        q = q.filter(BrandProfile.id == brand_id)
    if verification_status == "inferred":
        q = q.filter(PermitBrandMatch.review_status == "confirmed")
    elif verification_status == "unverified":
        q = q.filter(PermitBrandMatch.review_status == "candidate")
    if development_status:
        q = q.filter(PermitRecord.approval_stage == development_status)
    if observed_after:
        q = q.filter(RawSourceRecord.received_at >= observed_after)
    if observed_before:
        q = q.filter(RawSourceRecord.received_at <= observed_before)
    rows = q.order_by(PermitBrandMatch.id).offset(offset).limit(limit + 1).all()
    return dict(
        items=[serialize(row) for row in rows[:limit]],
        has_more=len(rows) > limit,
        predictive_status="unvalidated",
        projection="current_permit_company_matches",
    )


@router.get("/{event_id}", response_model=CommercialEventDetail)
def detail(event_id: str = Path(max_length=36), db: Session = Depends(get_db)):
    row = base_query(db).filter(PermitBrandMatch.id == event_id).first()
    if row is None:
        raise HTTPException(404, "Commercial evidence not found")
    match, _, permit, _ = row
    org = get_current_context().org_id
    history = (
        db.query(PermitEvent, RawSourceRecord)
        .join(RawSourceRecord, PermitEvent.raw_source_record_id == RawSourceRecord.id)
        .filter(
            PermitEvent.organization_id == org,
            RawSourceRecord.organization_id == org,
            RawSourceRecord.record_type == "permit",
            PermitEvent.permit_id == permit.id,
            RawSourceRecord.source_id == permit.source_id,
            RawSourceRecord.external_record_id == permit.external_record_id,
        )
        .order_by(PermitEvent.occurred_at, PermitEvent.id)
        .limit(101)
        .all()
    )
    return {
        **serialize(row),
        "revisions": [
            dict(
                id=event.id,
                event_type=event.event_type,
                status=event.status,
                occurred_at=event.occurred_at,
                observed_at=raw.received_at,
                source_record_id=raw.id,
            )
            for event, raw in history[:100]
        ],
        "revisions_truncated": len(history) > 100,
        "revision_semantics": "Retained permit lifecycle events; not exhaustive corporate event history.",
    }
