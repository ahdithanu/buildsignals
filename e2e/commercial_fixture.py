"""Opt-in synthetic five-brand browser data. Never imported by production app."""


def seed_commercial_fixture(db, org_id):
    from datetime import datetime, timezone

    from app.models.brand import BrandProfile, PermitBrandMatch
    from app.models.ingestion import (
        IngestionRun,
        IngestionSource,
        PermitEvent,
        PermitRecord,
        RawSourceRecord,
    )
    from app.utils.org_scope import RequestContext, reset_current_context, set_current_context

    token = set_current_context(RequestContext(org_id, None))
    try:
        source = IngestionSource(
            organization_id=org_id,
            key="synthetic-commercial",
            name="SYNTHETIC commercial fixture",
            adapter="manual",
            record_type="permit",
            is_active=False,
            settings={"synthetic_e2e_fixture": True, "schedule": {"enabled": False}},
        )
        db.add(source)
        db.flush()
        run = IngestionRun(organization_id=org_id, source_id=source.id, status="completed")
        db.add(run)
        db.flush()
        for index, (key, name) in enumerate(
            [
                ("starbucks", "Starbucks"),
                ("whole_foods", "Whole Foods"),
                ("costco", "Costco"),
                ("trader_joes", "Trader Joe's"),
                ("chick_fil_a", "Chick-fil-A"),
            ]
        ):
            brand = BrandProfile(
                organization_id=org_id,
                key=key,
                name=name,
                normalized_name=name.lower(),
                category="SYNTHETIC test",
            )
            db.add(brand)
            db.flush()
            raw = RawSourceRecord(
                organization_id=org_id,
                source_id=source.id,
                run_id=run.id,
                external_record_id=key,
                record_type="permit",
                content_hash=str(index) * 64,
                payload={"synthetic_e2e_fixture": True},
                received_at=datetime.now(timezone.utc),
            )
            db.add(raw)
            db.flush()
            permit = PermitRecord(
                organization_id=org_id,
                source_id=source.id,
                latest_raw_record_id=raw.id,
                external_record_id=key,
                normalization_hash=str(index) * 64,
                address="SYNTHETIC test address",
                description="SYNTHETIC browser evidence only",
                source_url="https://example.invalid/synthetic-evidence",
                latitude=39.9 + index * 0.01 if index else None,
                longitude=-83 if index else None,
                approval_stage="pre_approval",
            )
            db.add(permit)
            db.flush()
            db.add(
                PermitEvent(
                    organization_id=org_id,
                    permit_id=permit.id,
                    raw_source_record_id=raw.id,
                    source_event_id="synthetic-" + key,
                    event_type="status_changed",
                    status="SYNTHETIC retained revision",
                    occurred_at=datetime.now(timezone.utc),
                )
            )
            db.add(
                PermitBrandMatch(
                    organization_id=org_id,
                    permit_id=permit.id,
                    brand_id=brand.id,
                    first_raw_record_id=raw.id,
                    latest_raw_record_id=raw.id,
                    confidence=0.8,
                    matched_alias=name,
                    matched_field="description",
                    excerpt="SYNTHETIC test",
                    detector_version="synthetic",
                )
            )
        db.commit()
    finally:
        reset_current_context(token)
