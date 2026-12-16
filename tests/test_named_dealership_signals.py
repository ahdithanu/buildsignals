from __future__ import annotations

import csv

import pytest

from app.models.brand import BrandPartyFingerprint, PermitBrandMatch
from app.models.graph import GraphRelationship, GraphRelationshipEvidence
from app.models.ingestion import PermitRecord, RawSourceRecord
from app.schemas.brand import BrandDefinition
from app.services.brand_intelligence import (
    load_brand_catalog,
    rebuild_brand_party_fingerprints,
    sync_brand_catalog,
)
from tests.test_brand_intelligence import (
    _source_payload,
    _write_filing,
)
from tests.test_brand_intelligence import (
    internal_operator as internal_operator,
)

PROJECT = "DSLC - FRED ANDERSON KIA OF RALEIGH"
BRAND_KEY = "fred_anderson_kia"
BRAND_NAME = "Fred Anderson Kia"
DETECTOR_VERSION = "named-dealership-project-v1"


def _dealership_definition(*, name=BRAND_NAME, category="vehicle_dealership", alias=BRAND_NAME):
    return BrandDefinition(
        key=BRAND_KEY,
        name=name,
        category=category,
        scale=None,
        aliases=[{"alias": alias}],
        attributes={
            "signal_cohort": "national_retail",
            "watchlist_tags": ["national_retail", "retail_expansion", category],
        },
    )


def _ingest_development_plan(
    client, tmp_path, *, source_key="named_dealership_development_plan",
    source_settings=None, **overrides,
):
    csv_path = tmp_path / "named-dealership.csv"
    _write_filing(csv_path, project=PROJECT, description="Development plan")
    with csv_path.open(newline="") as handle:
        reader = csv.DictReader(handle)
        fieldnames = reader.fieldnames
        row = next(reader)
    row.update({
        "type": "Development plan",
        "status": "In Review",
        "address": "8919 Glenwood Ave",
        "city": "Raleigh",
        "state": "NC",
        **overrides,
    })
    with csv_path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerow(row)
    payload = _source_payload(str(csv_path), key=source_key)
    payload["settings"].update(source_settings or {})
    payload["jurisdiction"] = "Raleigh, NC"
    payload["field_mappings"].append(
        {"source_field": "owner", "canonical_field": "owner_name"}
    )
    response = client.post("/ingestion/sources", json=payload)
    assert response.status_code == 201, response.text
    source_id = response.json()["id"]
    run = client.post(f"/ingestion/sources/{source_id}/runs", json={"max_pages": 1})
    assert run.status_code == 201, run.text
    return source_id, row


def _replay_development_plan(client, tmp_path, source_id, **overrides):
    csv_path = tmp_path / "named-dealership.csv"
    with csv_path.open(newline="") as handle:
        reader = csv.DictReader(handle)
        fieldnames = reader.fieldnames
        row = next(reader)
    row.update(overrides)
    with csv_path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerow(row)
    response = client.post(f"/ingestion/sources/{source_id}/runs", json={"max_pages": 1})
    assert response.status_code == 201, response.text
    assert response.json()["records_failed"] == 0
    assert response.json()["records_updated"] == (1 if overrides else 0)


def test_catalog_defines_only_the_full_named_dealership_alias():
    entries = [entry for entry in load_brand_catalog() if entry.key == BRAND_KEY]

    assert len(entries) == 1
    entry = entries[0]
    assert entry.name == BRAND_NAME
    assert entry.category == "vehicle_dealership"
    assert entry.scale is None
    assert entry.is_active is True
    assert [alias.alias for alias in entry.aliases] == [BRAND_NAME]
    assert entry.attributes["signal_cohort"] == "national_retail"
    assert {"national_retail", "retail_expansion", "vehicle_dealership"} <= set(
        entry.attributes["watchlist_tags"]
    )


def test_shipped_catalog_detects_named_project_preserving_source_and_replay_identity(
    client, internal_operator, db, tmp_path
):
    sync_brand_catalog(db, load_brand_catalog())
    db.commit()

    source_id, source_row = _ingest_development_plan(client, tmp_path)

    permit = db.query(PermitRecord).one()
    raw = db.query(RawSourceRecord).one()
    assert raw.payload == source_row
    assert permit.project_name == PROJECT
    assert permit.permit_type == "Development plan"
    assert permit.description == "Development plan"
    assert permit.status == "In Review"
    assert permit.approval_stage == "pre_approval"
    assert permit.address == "8919 Glenwood Ave"
    assert permit.state == "NC"
    matches = db.query(PermitBrandMatch).all()
    assert len(matches) == 1
    match = matches[0]
    assert match.brand.key == BRAND_KEY
    assert match.review_status == "candidate"
    assert match.matched_alias == BRAND_NAME
    assert match.matched_field == "project_name"
    assert match.matched_fields == ["project_name"]
    assert "named_dealership_project" in match.rule_ids
    assert "retail_context" not in match.rule_ids
    assert match.detector_version == DETECTOR_VERSION
    assert "FRED ANDERSON KIA" in match.excerpt
    assert match.first_raw_record_id == match.latest_raw_record_id == raw.id
    relationship = db.query(GraphRelationship).filter(
        GraphRelationship.attributes["brand_match_id"].as_string() == match.id
    ).one()
    assert relationship.is_current is True
    evidence_ids = {e.id for e in db.query(GraphRelationshipEvidence).filter_by(
        relationship_id=relationship.id
    ).all()}
    assert len(evidence_ids) == 1
    identity = (permit.id, raw.id, raw.content_hash, match.id, relationship.id)

    listed = client.get("/permit-brand-matches?approval_stage=pre_approval&cohort=national_retail")
    assert listed.status_code == 200, listed.text
    assert [item["id"] for item in listed.json()] == [match.id]
    assert listed.json()[0]["detector_version"] == DETECTOR_VERSION
    assert listed.json()[0]["permit"]["project_name"] == PROJECT

    rerun = client.post(f"/ingestion/sources/{source_id}/runs", json={"max_pages": 1})
    assert rerun.status_code == 201, rerun.text
    db.expire_all()
    permit = db.query(PermitRecord).one()
    raw = db.query(RawSourceRecord).one()
    match = db.query(PermitBrandMatch).one()
    relationship = db.query(GraphRelationship).filter(
        GraphRelationship.attributes["brand_match_id"].as_string() == match.id
    ).one()
    assert (permit.id, raw.id, raw.content_hash, match.id, relationship.id) == identity
    assert raw.payload == source_row
    assert match.first_raw_record_id == match.latest_raw_record_id == raw.id
    assert match.review_status == "candidate"
    assert match.detector_version == DETECTOR_VERSION
    assert relationship.is_current is True
    assert {e.id for e in db.query(GraphRelationshipEvidence).filter_by(
        relationship_id=relationship.id
    ).all()} == evidence_ids


@pytest.mark.parametrize("project", [
    PROJECT,
    "DSLC - Fred Anderson Kia of Raleigh",
    "DSLC - FRED-ANDERSON KIA OF RALEIGH",
])
def test_full_dealership_project_name_supplies_its_own_context(
    client, internal_operator, db, tmp_path, project
):
    sync_brand_catalog(db, [_dealership_definition()])
    db.commit()

    _ingest_development_plan(client, tmp_path, project=project)

    matches = db.query(PermitBrandMatch).all()
    assert len(matches) == 1
    assert matches[0].matched_field == "project_name"
    assert matches[0].detector_version == DETECTOR_VERSION
    assert "named_dealership_project" in matches[0].rule_ids


@pytest.mark.parametrize("overrides", [
    {"project": "DSLC - KIA OF RALEIGH"},
    {"project": "DSLC - FRED ANDERSON OF RALEIGH"},
    {"project": "DSLC - FRED ANDERSON KIAN OF RALEIGH"},
    {"project": "DSLC", "owner": BRAND_NAME},
    {"project": "DSLC", "applicant": BRAND_NAME},
    {"project": "DSLC", "description": BRAND_NAME},
    {"project": "DSLC", "contractor": BRAND_NAME},
    {"project": "DSLC", "architect": BRAND_NAME},
    {"stage": "approved", "status": "Approved"},
    {"status": "Cancelled"},
    {"status": "Withdrawn"},
    {"project": "DSLC - NEAR FRED ANDERSON KIA"},
    {"project": "DSLC - FORMER FRED ANDERSON KIA"},
    {"project": "DSLC - ADJACENT TO FRED ANDERSON KIA"},
])
def test_contextless_development_plan_rejects_non_project_and_ineligible_mentions(
    client, internal_operator, db, tmp_path, overrides
):
    sync_brand_catalog(db, [_dealership_definition()])
    db.commit()

    _ingest_development_plan(client, tmp_path, **overrides)

    assert db.query(PermitRecord).count() == 1
    assert db.query(PermitBrandMatch).count() == 0


@pytest.mark.parametrize("definition,project", [
    (_dealership_definition(name="Fred Anderson Kia Group"), PROJECT),
    (_dealership_definition(name="Anderson Kia", alias="Anderson Kia"), PROJECT),
    (_dealership_definition(name="Kia", alias="Kia"), PROJECT),
    (_dealership_definition(category="specialty_retail"), PROJECT),
    (_dealership_definition(name="Starbucks", category="restaurant", alias="Starbucks"),
     "DSLC - STARBUCKS OF RALEIGH"),
])
def test_project_context_exception_requires_dealership_full_name_of_at_least_three_words(
    client, internal_operator, db, tmp_path, definition, project
):
    sync_brand_catalog(db, [definition])
    db.commit()

    _ingest_development_plan(client, tmp_path, project=project)

    assert db.query(PermitBrandMatch).count() == 0


def test_normal_retail_context_keeps_existing_description_alias_rules(
    client, internal_operator, db, tmp_path
):
    sync_brand_catalog(db, load_brand_catalog())
    db.commit()

    _ingest_development_plan(
        client, tmp_path, project="Coffee tenant improvement",
        description="Interior retail build-out for Starbucks Coffee",
    )

    match = db.query(PermitBrandMatch).one()
    assert match.brand.key == "starbucks"
    assert match.matched_field == "description"
    assert match.confidence == 0.92
    assert match.detector_version == "brand-alias-v2"
    assert "retail_context" in match.rule_ids
    assert "named_dealership_project" not in match.rule_ids


@pytest.mark.parametrize("reference", [
    "redevelopment of the former site of",
    "redevelopment of the former dealership site of",
    "parcel adjacent to the site of",
    "parcel adjacent to the dealership",
    "neighboring site to",
    "neighbor site of",
    "parcel across from the site of",
    "parcel next to the",
    "parcel next to the dealership site of",
    "parcel across from the dealership",
])
def test_indirect_site_reference_does_not_identify_the_project_dealership(
    client, internal_operator, db, tmp_path, reference
):
    sync_brand_catalog(db, [_dealership_definition()])
    db.commit()

    _ingest_development_plan(client, tmp_path, project=f"DSLC - {reference} {BRAND_NAME}")

    assert db.query(PermitRecord).count() == 1
    assert db.query(PermitBrandMatch).count() == 0


@pytest.mark.parametrize("future_opening", [False, True])
def test_named_dealership_with_normal_retail_context_retains_v2_provenance(
    client, internal_operator, db, tmp_path, future_opening
):
    sync_brand_catalog(db, [_dealership_definition()])
    db.commit()
    settings = {
        "retailer_opening_signal": True,
        "opening_signal_date_field": "filed",
    } if future_opening else {}

    _ingest_development_plan(
        client, tmp_path, description="Retail tenant improvement",
        filed="2099-08-01", source_settings=settings,
    )

    match = db.query(PermitBrandMatch).one()
    assert match.matched_field == "project_name"
    assert match.confidence == 0.98
    assert match.detector_version == "brand-alias-v2"
    expected_rules = [
        "approved_retailer_opening", "future_first_sale_date",
    ] if future_opening else ["pre_approval"]
    assert match.rule_ids == [
        *expected_rules, "stable_location", "retail_context", "exact_alias",
        "national_retail_cohort",
    ]


@pytest.mark.parametrize("overrides", [
    {"status": "Cancelled"},
    {"status": "Withdrawn"},
    {"status": "Denied"},
    {"stage": "approved", "status": "Approved"},
    {"project": "DSLC - Unidentified development"},
])
def test_changed_filing_retracts_named_candidate_without_deleting_history(
    client, internal_operator, db, tmp_path, overrides
):
    sync_brand_catalog(db, [_dealership_definition()])
    db.commit()
    source_id, _ = _ingest_development_plan(client, tmp_path)
    match = db.query(PermitBrandMatch).one()
    match_id, permit_id, first_raw_id = match.id, match.permit_id, match.first_raw_record_id
    relationship = db.query(GraphRelationship).filter(
        GraphRelationship.attributes["brand_match_id"].as_string() == match_id
    ).one()
    relationship_id = relationship.id
    original_evidence_ids = {row.id for row in db.query(GraphRelationshipEvidence).filter_by(
        relationship_id=relationship_id
    ).all()}

    _replay_development_plan(client, tmp_path, source_id, **overrides)
    db.expire_all()

    match = db.query(PermitBrandMatch).one()
    permit = db.query(PermitRecord).one()
    assert (match.id, match.permit_id, permit.id) == (match_id, permit_id, permit_id)
    assert match.review_status == "retracted"
    assert match.first_raw_record_id == first_raw_id
    assert match.latest_raw_record_id == permit.latest_raw_record_id != first_raw_id
    assert db.query(RawSourceRecord).count() == 2
    assert db.get(RawSourceRecord, first_raw_id).payload["project"] == PROJECT
    assert db.get(GraphRelationship, relationship_id).is_current is False
    assert original_evidence_ids <= {
        row.id for row in db.query(GraphRelationshipEvidence).filter_by(
            relationship_id=relationship_id
        ).all()
    }
    listed = client.get("/permit-brand-matches?review_status=candidate")
    assert listed.status_code == 200, listed.text
    assert listed.json() == []


@pytest.mark.parametrize("review_status", ["confirmed", "dismissed"])
@pytest.mark.parametrize("overrides", [
    {},
    {"status": "Cancelled"},
    {"stage": "approved", "status": "Approved"},
    {"project": "DSLC - Unidentified development"},
])
def test_named_dealership_replay_preserves_human_review_decisions(
    client, internal_operator, db, tmp_path, review_status, overrides
):
    sync_brand_catalog(db, [_dealership_definition()])
    db.commit()
    source_id, _ = _ingest_development_plan(client, tmp_path)
    match = db.query(PermitBrandMatch).one()
    match_id, first_raw_id = match.id, match.first_raw_record_id
    reviewed = client.patch(
        f"/permit-brand-matches/{match_id}", json={"review_status": review_status}
    )
    assert reviewed.status_code == 200, reviewed.text

    _replay_development_plan(client, tmp_path, source_id, **overrides)
    db.expire_all()

    match = db.query(PermitBrandMatch).one()
    assert match.id == match_id
    assert match.review_status == review_status
    assert match.first_raw_record_id == first_raw_id
    if review_status == "dismissed":
        relationship = db.query(GraphRelationship).filter(
            GraphRelationship.attributes["brand_match_id"].as_string() == match_id
        ).one()
        assert relationship.is_current is False


def test_unconfirmed_named_candidates_cannot_seed_party_history_predictions(
    client, internal_operator, db, tmp_path
):
    sync_brand_catalog(db, [_dealership_definition()])
    db.commit()
    parties = {"contractor": "Northstar Retail Builders", "architect": "Studio Twenty One"}
    for index in range(2):
        case_path = tmp_path / str(index)
        case_path.mkdir()
        _ingest_development_plan(
            client, case_path, source_key=f"unconfirmed_dealership_{index}", **parties,
        )
    matches = db.query(PermitBrandMatch).all()
    assert len(matches) == 2
    assert all(match.review_status == "candidate" for match in matches)
    assert db.query(BrandPartyFingerprint).count() == 0

    rebuild_brand_party_fingerprints(db, matches[0].brand_id)
    db.commit()
    assert db.query(BrandPartyFingerprint).count() == 0
    _ingest_development_plan(
        client, tmp_path, source_key="unnamed_dealership",
        project="Confidential tenant improvement", description="Retail tenant build-out",
        **parties,
    )

    assert db.query(PermitRecord).count() == 3
    assert db.query(PermitBrandMatch).count() == 2
    assert db.query(PermitBrandMatch).filter_by(matched_field="historical_parties").count() == 0
    assert db.query(BrandPartyFingerprint).count() == 0


@pytest.mark.parametrize("kind", ["dealership", "ordinary_retail"])
@pytest.mark.parametrize("transition", ["invalid_stage", "lost_location"])
@pytest.mark.parametrize("review_status", ["candidate", "confirmed", "dismissed"])
def test_ineligible_early_returns_retract_only_unreviewed_candidates(
    client, internal_operator, db, tmp_path, kind, transition, review_status,
):
    from app.services.brand_intelligence import detect_permit_brands

    sync_brand_catalog(db, load_brand_catalog())
    db.commit()
    overrides = {} if kind == "dealership" else {
        "project": "Coffee improvement", "description": "Retail build-out for Starbucks Coffee",
    }
    _ingest_development_plan(client, tmp_path, **overrides)
    permit, match = db.query(PermitRecord).one(), db.query(PermitBrandMatch).one()
    raw = db.get(RawSourceRecord, permit.latest_raw_record_id)
    match.review_status = review_status
    if transition == "invalid_stage":
        permit.approval_stage = None
    else:
        permit.address = permit.parcel_id = None
    assert detect_permit_brands(db, permit, raw) == []
    assert match.review_status == ("retracted" if review_status == "candidate" else review_status)
    assert match.first_raw_record_id == match.latest_raw_record_id == raw.id
