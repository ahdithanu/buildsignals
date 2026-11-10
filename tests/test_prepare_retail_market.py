from uuid import uuid4

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session

from app.db import Base
from app.models.brand import BrandProfile, PermitBrandMatch
from app.models.deal import Deal
from app.models.graph import GraphEntity
from app.models.ingestion import IngestionRun, IngestionSource, PermitRecord, RawSourceRecord
from app.models.organization import Organization
from app.services.demo_access import DEMO_ORG_ID
from app.utils.org_scope import RequestContext, reset_current_context, set_current_context
from scripts.prepare_retail_market import prepare_market

KEY = "miami_dade_fl_wasd_unincorporated_permits_narrow"


@pytest.fixture
def market(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'market.db'}")
    event.listen(engine, "connect", lambda conn, _: conn.execute("PRAGMA foreign_keys=ON"))
    Base.metadata.create_all(engine)
    org = str(uuid4())
    token = set_current_context(RequestContext(org, "test"))
    with Session(engine) as db:
        db.add(Organization(id=org, name="Fixture", slug=org))
        db.commit()
        yield db, org
    reset_current_context(token)
    engine.dispose()


def filing(db, org, *, identifier="001", key=KEY, latitude=25.7, **values):
    source = db.query(IngestionSource).filter_by(organization_id=org, key=key).first()
    if source is None:
        source = IngestionSource(organization_id=org, key=key, name="Fixture", adapter="arcgis")
        db.add(source)
        db.flush()
    run = IngestionRun(organization_id=org, source_id=source.id, status="completed")
    db.add(run)
    db.flush()
    raw = RawSourceRecord(organization_id=org, source_id=source.id, run_id=run.id,
                          external_record_id=identifier, content_hash=identifier,
                          payload={"description": "Starbucks coffee retail tenant improvement"})
    db.add(raw)
    db.flush()
    permit = PermitRecord(id=identifier, organization_id=org, source_id=source.id,
                          latest_raw_record_id=raw.id, external_record_id=identifier,
                          normalization_hash="fixture", approval_stage="pre_approval",
                          description="Starbucks coffee retail tenant improvement",
                          address="100 Main St", city="Miami", state="FL",
                          latitude=latitude, longitude=-80.2)
    for key, value in values.items():
        setattr(permit, key, value)
    db.add(permit)
    db.commit()
    return permit


def test_candidate_idempotence_graph_and_caller_transaction(market):
    db, org = market
    filing(db, org)
    first = prepare_market(db, KEY, dry_run=False)
    assert first["profiles_created"] > 0
    assert first["matches_created"] == first["permits_projected"] == 1
    match = db.query(PermitBrandMatch).one()
    assert match.review_status == "candidate"
    assert match.brand.key == "starbucks"
    assert db.query(GraphEntity).count() > 0
    assert db.query(Deal).count() == 0
    second = prepare_market(db, KEY, dry_run=False)
    assert second["profiles_created"] == second["matches_created"] == 0
    assert second["permits_skipped_existing"] == 1
    db.rollback()
    assert db.query(BrandProfile).count() == db.query(PermitBrandMatch).count() == 0


@pytest.mark.parametrize("status", ["candidate", "confirmed", "rejected", "retracted"])
def test_review_states_unchanged(market, status):
    db, org = market
    filing(db, org)
    prepare_market(db, KEY, dry_run=False)
    match = db.query(PermitBrandMatch).one()
    match.review_status = status
    db.commit()
    previous_seen = match.last_seen_at
    assert prepare_market(db, KEY, dry_run=False)["permits_detected"] == 0
    assert match.review_status == status
    assert match.last_seen_at == previous_seen


def test_default_diagnostics_execute_no_writes(market):
    db, org = market
    filing(db, org)
    statements = []
    listener = lambda conn, cursor, statement, params, context, many: statements.append(statement)
    event.listen(db.get_bind(), "before_cursor_execute", listener)
    try:
        result = prepare_market(db, KEY)
    finally:
        event.remove(db.get_bind(), "before_cursor_execute", listener)
    assert result["permits_selected"] == 1
    assert not any(s.lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE")) for s in statements)
    assert db.query(BrandProfile).count() == 0


@pytest.mark.parametrize("limit", [0, -1, 501, True, 1.5])
def test_bad_limit(market, limit):
    with pytest.raises(ValueError, match="limit"):
        prepare_market(market[0], KEY, limit, dry_run=False)


def test_demo_and_missing_context_rejected(market):
    for context in (None, RequestContext(DEMO_ORG_ID, "test")):
        token = set_current_context(context)
        try:
            with pytest.raises(ValueError, match="non-demo"):
                prepare_market(market[0], KEY, dry_run=False)
        finally:
            reset_current_context(token)


def test_scope_geo_stage_active_and_order(market):
    db, org = market
    filing(db, org, identifier="002")
    filing(db, org, identifier="001")
    filing(db, org, identifier="003", latitude=None)
    filing(db, org, identifier="004", latitude=91)
    filing(db, org, identifier="005", is_active=False)
    filing(db, org, identifier="006", approval_stage="unknown")
    assert prepare_market(db, KEY)["permits_selected"] == 2
    result = prepare_market(db, KEY, 1, dry_run=False)
    assert result["permits_selected"] == 1
    assert db.query(PermitBrandMatch).one().permit_id == "001"


def test_tenant_isolation_and_existing_catalog_not_overwritten(market):
    db, org = market
    other = str(uuid4())
    db.add(Organization(id=other, name="Other", slug=other))
    db.commit()
    filing(db, other, identifier="other")
    with pytest.raises(ValueError, match="source"):
        prepare_market(db, KEY, dry_run=False)
    filing(db, org)
    custom = BrandProfile(organization_id=org, key="starbucks", name="Custom name",
                          normalized_name="custom name", is_active=False)
    db.add(custom)
    db.commit()
    result = prepare_market(db, KEY, dry_run=False)
    assert result["profiles_created"] == result["matches_created"] == 0
    assert custom.name == "Custom name"
    assert custom.is_active is False
    assert db.query(BrandProfile).count() == 1
    assert db.query(PermitBrandMatch).count() == 0


def test_allowlist_and_inactive_source(market):
    db, org = market
    permit = filing(db, org)
    with pytest.raises(ValueError, match="allowlist"):
        prepare_market(db, "unreviewed", dry_run=False)
    permit.source.is_active = False
    db.commit()
    with pytest.raises(ValueError, match="source"):
        prepare_market(db, KEY, dry_run=False)


def test_foreign_raw_excluded_and_foreign_catalog_does_not_block_seed(market):
    db, org = market
    other = str(uuid4())
    db.add(Organization(id=other, name="Other", slug=other))
    db.commit()
    foreign = filing(db, other, identifier="foreign")
    local = filing(db, org)
    local.latest_raw_record_id = foreign.latest_raw_record_id
    db.add(BrandProfile(organization_id=other, key="starbucks", name="Other custom",
                        normalized_name="other custom"))
    db.commit()
    assert prepare_market(db, KEY)["permits_selected"] == 0
    result = prepare_market(db, KEY, dry_run=False)
    assert result["profiles_created"] > 0
    assert result["matches_created"] == 0
    assert db.query(BrandProfile).filter_by(organization_id=other).one().name == "Other custom"
