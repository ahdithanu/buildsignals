"""Synthetic retained evidence only; no source acquisition or predictive claim."""

from datetime import datetime, timezone

import pytest

from app.models.brand import BrandProfile, PermitBrandMatch
from app.models.ingestion import (
    IngestionRun,
    IngestionSource,
    PermitEvent,
    PermitRecord,
    RawSourceRecord,
)


@pytest.fixture
def seeded(client, db, monkeypatch):
    monkeypatch.setenv("COMMERCIAL_EXPANSION_ENABLED", "true")
    r = client.post(
        "/v1/auth/register",
        json={
            "email": "commercial@example.com",
            "password": "StrongReviewPass42!",
            "full_name": "Test Reviewer",
        },
    )
    assert r.status_code == 201, r.text
    session = r.json()
    org = session["organization_id"]
    source = IngestionSource(
        organization_id=org,
        key="synthetic-commercial",
        name="SYNTHETIC",
        adapter="manual",
        record_type="permit",
    )
    db.add(source)
    db.flush()
    run = IngestionRun(organization_id=org, source_id=source.id, status="completed")
    db.add(run)
    db.flush()
    raw = RawSourceRecord(
        organization_id=org,
        source_id=source.id,
        run_id=run.id,
        external_record_id="synthetic-one",
        content_hash="a" * 64,
        payload={"synthetic": True},
        received_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )
    db.add(raw)
    db.flush()
    brand = BrandProfile(
        organization_id=org, key="starbucks", name="Starbucks", normalized_name="starbucks"
    )
    permit = PermitRecord(
        organization_id=org,
        source_id=source.id,
        latest_raw_record_id=raw.id,
        external_record_id=raw.external_record_id,
        normalization_hash="b" * 64,
        address="SYNTHETIC address",
        latitude=40,
        longitude=-83,
        source_url="https://example.gov/synthetic",
        approval_stage="pre_approval",
        description="SYNTHETIC permit, not an opening",
    )
    db.add_all([brand, permit])
    db.flush()
    match = PermitBrandMatch(
        organization_id=org,
        brand_id=brand.id,
        permit_id=permit.id,
        first_raw_record_id=raw.id,
        latest_raw_record_id=raw.id,
        confidence=0.8,
        matched_alias="Starbucks",
        matched_field="description",
        excerpt="SYNTHETIC",
        detector_version="test",
    )
    db.add(match)
    db.flush()
    event = PermitEvent(
        organization_id=org,
        permit_id=permit.id,
        raw_source_record_id=raw.id,
        source_event_id="synthetic-event",
        event_type="status_changed",
        status="Under Review",
        occurred_at=datetime(2025, 12, 1, tzinfo=timezone.utc),
    )
    db.add(event)
    db.commit()
    return {
        "headers": {"Authorization": "Bearer " + session["access_token"]},
        "match": match,
        "permit": permit,
        "brand": brand,
        "raw": raw,
    }


def test_projection_unknowns_and_provenance(client, seeded):
    body = client.get("/v1/commercial-events", headers=seeded["headers"]).json()
    assert len(body["items"]) == 1
    item = body["items"][0]
    assert item["verification_status"] == "unverified"
    assert item["event_type"] == "building_permit"
    assert item["opening_date"] is None and item["investment_value"] is None
    assert item["historical_known_then"] is False
    assert item["source_record_id"] == seeded["raw"].id
    detail = client.get("/v1/commercial-events/" + item["id"], headers=seeded["headers"]).json()
    assert detail["revisions"][0]["status"] == "Under Review"
    assert detail["revisions_truncated"] is False
    assert "payload" not in str(detail)


def test_filters_bounds_and_invalid_windows(client, seeded):
    h = seeded["headers"]
    for query in [
        "brand_id=other",
        "min_confidence=.9",
        "verification_status=inferred",
        "development_status=approved",
        "observed_after=2027-01-01T00:00:00Z",
    ]:
        assert client.get("/v1/commercial-events?" + query, headers=h).json()["items"] == []
    for query in [
        "limit=201",
        "offset=10001",
        "event_type=opening",
        "min_confidence=2",
        "observed_after=2026-01-01T00:00:00",
        "observed_after=2027-01-01T00:00:00Z&observed_before=2026-01-01T00:00:00Z",
    ]:
        assert client.get("/v1/commercial-events?" + query, headers=h).status_code == 422


def test_disabled_anonymous_and_cross_tenant(client, seeded, monkeypatch):
    assert client.get("/v1/commercial-events").status_code == 401
    r = client.post(
        "/v1/auth/register",
        json={
            "email": "other@example.com",
            "password": "StrongReviewPass42!",
            "full_name": "Other",
        },
    )
    other = {"Authorization": "Bearer " + r.json()["access_token"]}
    assert client.get("/v1/commercial-events", headers=other).json()["items"] == []
    assert (
        client.get("/v1/commercial-events/" + seeded["match"].id, headers=other).status_code == 404
    )
    monkeypatch.delenv("COMMERCIAL_EXPANSION_ENABLED")
    assert client.get("/v1/commercial-events", headers=seeded["headers"]).status_code == 404


def test_stale_match_retraction_and_unsafe_url(client, db, seeded):
    h = seeded["headers"]
    permit = seeded["permit"]
    match = seeded["match"]
    permit.source_url = "javascript:alert(1)"
    permit.latitude = 91
    db.commit()
    item = client.get("/v1/commercial-events", headers=h).json()["items"][0]
    assert item["source_url"] is None and item["latitude"] is None and item["longitude"] is None
    match.review_status = "retracted"
    db.commit()
    assert client.get("/v1/commercial-events", headers=h).json()["items"] == []
    match.review_status = "confirmed"
    old = seeded["raw"]
    revision = RawSourceRecord(
        organization_id=old.organization_id,
        source_id=old.source_id,
        run_id=old.run_id,
        external_record_id=old.external_record_id,
        content_hash="c" * 64,
        payload={"synthetic_revision": True},
    )
    db.add(revision)
    db.flush()
    permit.latest_raw_record_id = revision.id
    db.commit()
    assert client.get("/v1/commercial-events", headers=h).json()["items"] == []


def test_catalog_configuration_does_not_seed_or_expand_implicitly(client, seeded, monkeypatch):
    h = seeded["headers"]
    assert client.get("/v1/commercial-events/companies", headers=h).json() == [
        {"id": seeded["brand"].id, "key": "starbucks", "name": "Starbucks"}
    ]
    monkeypatch.setenv("COMMERCIAL_EXPANSION_COMPANY_KEYS", "costco")
    assert client.get("/v1/commercial-events/companies", headers=h).json() == []
    assert client.get("/v1/commercial-events", headers=h).json()["items"] == []


def test_confirmed_company_match_never_confirms_an_opening(client, db, seeded):
    seeded["match"].review_status = "confirmed"
    db.commit()
    item = client.get(
        "/v1/commercial-events?verification_status=inferred", headers=seeded["headers"]
    ).json()["items"][0]
    assert item["verification_status"] == "inferred" and item["event_type"] == "building_permit"
    assert item["opening_date"] is None
    assert (
        client.post("/v1/commercial-events", headers=seeded["headers"], json={}).status_code == 405
    )


def test_cross_kind_raw_evidence_refuses_projection(client, db, seeded):
    old = seeded["raw"]
    invalid = RawSourceRecord(
        organization_id=old.organization_id,
        source_id=old.source_id,
        run_id=old.run_id,
        external_record_id=old.external_record_id,
        content_hash="d" * 64,
        payload={"synthetic": True},
        record_type="parcel",
    )
    db.add(invalid)
    db.flush()
    seeded["permit"].latest_raw_record_id = invalid.id
    seeded["match"].latest_raw_record_id = invalid.id
    db.commit()
    assert client.get("/v1/commercial-events", headers=seeded["headers"]).json()["items"] == []


def test_stable_pagination_over_unique_matches(client, db, seeded):
    old = seeded["match"]
    brand = BrandProfile(
        organization_id=old.organization_id, key="costco", name="Costco", normalized_name="costco"
    )
    db.add(brand)
    db.flush()
    db.add(
        PermitBrandMatch(
            organization_id=old.organization_id,
            brand_id=brand.id,
            permit_id=old.permit_id,
            first_raw_record_id=old.first_raw_record_id,
            latest_raw_record_id=old.latest_raw_record_id,
            confidence=0.7,
            matched_alias="Costco",
            matched_field="description",
            excerpt="SYNTHETIC",
            detector_version="test",
        )
    )
    db.commit()
    h = seeded["headers"]
    first = client.get("/v1/commercial-events?limit=1", headers=h).json()
    second = client.get("/v1/commercial-events?limit=1&offset=1", headers=h).json()
    assert first["has_more"] is True and second["has_more"] is False
    assert first["items"][0]["id"] != second["items"][0]["id"]
    assert client.get("/v1/commercial-events?limit=1", headers=h).json() == first


def test_history_excludes_cross_kind_evidence(client, db, seeded):
    old = seeded["raw"]
    h = seeded["headers"]
    raw = RawSourceRecord(
        organization_id=old.organization_id,
        source_id=old.source_id,
        run_id=old.run_id,
        external_record_id=old.external_record_id,
        content_hash="e" * 64,
        payload={"synthetic": True},
        record_type="parcel",
    )
    db.add(raw)
    db.flush()
    db.add(
        PermitEvent(
            organization_id=old.organization_id,
            permit_id=seeded["permit"].id,
            raw_source_record_id=raw.id,
            source_event_id="bad-cross-kind",
            event_type="status_changed",
            occurred_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
        )
    )
    db.commit()
    result = client.get("/v1/commercial-events/" + seeded["match"].id, headers=h).json()
    assert len(result["revisions"]) == 1 and result["revisions"][0]["source_record_id"] == old.id
