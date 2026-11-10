"""Bounded, offline retail candidate preparation; CLI defaults to diagnostics."""
from __future__ import annotations

import argparse
import json
from uuid import UUID

from sqlalchemy.orm import joinedload

from app.models.brand import BrandAlias, BrandProfile, PermitBrandMatch
from app.models.ingestion import IngestionSource, PermitRecord, RawSourceRecord
from app.models.organization import Organization
from app.services.brand_intelligence import (
    detect_permit_brands,
    load_brand_catalog,
    sync_brand_catalog,
)
from app.services.demo_access import DEMO_ORG_ID
from app.services.ingestion.service import project_permit_to_graph
from app.utils.org_scope import (
    DEFAULT_ORG_ID,
    SYSTEM_USER_ID,
    RequestContext,
    get_org_id,
    reset_current_context,
    set_current_context,
)

SOURCE_KEYS = frozenset({
    "miami_dade_fl_wasd_unincorporated_permits_narrow",
    "orlando_fl_permit_applications",
})


def prepare_market(db, source_key: str, limit: int = 500, *, dry_run: bool = True):
    """Prepare candidates in the caller's transaction, without committing."""
    org = get_org_id()
    if not org or org in {DEMO_ORG_ID, DEFAULT_ORG_ID}:
        raise ValueError("Explicit non-demo organization required")
    if type(limit) is not int or not 1 <= limit <= 500:
        raise ValueError("limit must be between 1 and 500")
    if source_key not in SOURCE_KEYS:
        raise ValueError("Source is outside the reviewed market allowlist")
    with db.no_autoflush:
        organization_query = db.query(Organization).filter(
            Organization.id == org, Organization.is_active.is_(True))
        # Serialize catalog initialization between invocations for one tenant.
        if not dry_run:
            organization_query = organization_query.with_for_update()
        if organization_query.one_or_none() is None:
            raise ValueError("Active destination organization required")
        source = db.query(IngestionSource).filter(
            IngestionSource.organization_id == org, IngestionSource.key == source_key,
            IngestionSource.is_active.is_(True), IngestionSource.record_type == "permit",
        ).one_or_none()
        if source is None:
            raise ValueError("Active tenant permit source required")
        profiles = db.query(BrandProfile).filter(BrandProfile.organization_id == org).count()
        rows = db.query(PermitRecord, RawSourceRecord).join(
            RawSourceRecord, RawSourceRecord.id == PermitRecord.latest_raw_record_id,
        ).filter(
            PermitRecord.organization_id == org, PermitRecord.source_id == source.id,
            PermitRecord.is_active.is_(True),
            PermitRecord.approval_stage.in_(("pre_approval", "approved")),
            PermitRecord.latitude.between(-90, 90),
            PermitRecord.longitude.between(-180, 180),
            RawSourceRecord.organization_id == org, RawSourceRecord.source_id == source.id,
            RawSourceRecord.record_type == "permit",
        ).order_by(PermitRecord.id).limit(limit).all()
        existing = set()
        if rows:
            existing = {permit_id for (permit_id,) in db.query(PermitBrandMatch.permit_id).filter(
                PermitBrandMatch.organization_id == org,
                PermitBrandMatch.permit_id.in_([permit.id for permit, _ in rows]),
            ).all()}
        result = dict(profiles_existing=profiles, profiles_created=0, permits_selected=len(rows),
                      permits_skipped_existing=len(existing), permits_detected=0,
                      matches_created=0, permits_projected=0)
        if dry_run:
            return result
        if profiles == 0:
            result["profiles_created"] = sync_brand_catalog(db, load_brand_catalog()).created
        aliases = db.query(BrandAlias).join(BrandProfile).options(joinedload(BrandAlias.brand)).filter(
            BrandAlias.organization_id == org, BrandProfile.organization_id == org,
            BrandAlias.is_active.is_(True), BrandProfile.is_active.is_(True),
        ).all()
        for permit, raw in rows:
            if permit.id in existing:
                continue
            matches = detect_permit_brands(db, permit, raw, aliases=aliases)
            result["permits_detected"] += 1
            result["matches_created"] += len(matches)
            if matches:
                project_permit_to_graph(db, permit)
                result["permits_projected"] += 1
        db.flush()
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--organization-id", type=UUID, required=True)
    parser.add_argument("--source-key", choices=sorted(SOURCE_KEYS), required=True)
    parser.add_argument("--limit", type=int, default=500)
    parser.add_argument("--confirm-production", action="store_true")
    args = parser.parse_args()
    from app.db import SessionLocal

    token = set_current_context(RequestContext(str(args.organization_id), SYSTEM_USER_ID))
    try:
        with SessionLocal() as db:
            result = prepare_market(db, args.source_key, args.limit,
                                    dry_run=not args.confirm_production)
            if args.confirm_production:
                db.commit()
            else:
                db.rollback()
            print(json.dumps(result), flush=True)
    finally:
        reset_current_context(token)


if __name__ == "__main__":
    main()
