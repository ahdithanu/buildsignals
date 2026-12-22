"""Opt-in summary proof on a nonce-marked restricted disposable PostgreSQL role."""
from datetime import datetime, timezone
from uuid import uuid4

import pytest
from sqlalchemy import select, text

from app.models.ingestion import IngestionSource, PermitRecord
from app.services.demo_access import demo_read_only
from app.services.permit_activity_scores import get_permit_activity_regions
from tests.research_postgres_support import URL, tenant_session
from tests.test_map_coverage import inventory_writer

pytestmark = pytest.mark.skipif(not URL, reason="Dedicated disposable snapshot PostgreSQL URL not set")


def test_regions_actual_pg_readonly_fences_and_complete_multistate_counts():
    own, foreign = str(uuid4()), str(uuid4())
    with tenant_session(own) as db:
        add = inventory_writer(db, own)
        for index in range(31):
            add(state="\tfl\n", jurisdiction=f"Town {index:02}", filed_at=None,
                latitude=None, longitude=None)
        add(state="FL", jurisdiction="town 00")
        add(state="TX", jurisdiction="Town 00")
        add(state="CA", jurisdiction="Unlocated", latitude=None, longitude=None)
        add(state="invalid", jurisdiction=None)
        add(kind="planning", state="NJ", jurisdiction="Not permit activity")
        retired = add(state="GA", jurisdiction="Retired")
        retired.is_active = False
        db.commit()
    with tenant_session(foreign) as db:
        secret = inventory_writer(db, foreign)(state="AZ", jurisdiction="Foreign private town")
        foreign_id = secret.id
        db.commit()
    token = demo_read_only.set(True)
    try:
        with tenant_session(own) as db:
            assert db.scalar(text("SHOW transaction_read_only")) == "on"
            assert db.execute(text("SELECT rolsuper,rolbypassrls FROM pg_roles WHERE rolname=current_user")).one() == (False, False)
            assert db.scalar(select(PermitRecord.id).where(PermitRecord.id == foreign_id)) is None
            result = get_permit_activity_regions(db)
            assert result.total_records == 35 and result.total_jurisdictions == 34
            assert {row.state: (row.total, row.jurisdictions) for row in result.regions} == {
                "FL": (32, 31), "TX": (1, 1), "CA": (1, 1), "__unknown__": (1, 1),
            }
            assert not db.new and not db.dirty and not db.deleted
            assert db.scalar(text("SHOW transaction_read_only")) == "on"
        with tenant_session(foreign) as db:
            result = get_permit_activity_regions(db)
            assert result.total_records == result.total_jurisdictions == 1
            assert result.regions[0].state == "AZ"
    finally:
        demo_read_only.reset(token)


@pytest.mark.parametrize("flag,included", [(None, True), (False, True), (True, False),
    ("false", False), ("garbage", False), ({}, False), ([], False), (0, False), (1, False)])
def test_regions_actual_pg_context_types_match_existing_recency_rules(flag, included):
    org = str(uuid4())
    with tenant_session(org) as db:
        row = inventory_writer(db, org)(filed_at=datetime.now(timezone.utc))
        db.get(IngestionSource, row.source_id).settings = {"context_only": flag}
        db.commit()
    token = demo_read_only.set(True)
    try:
        with tenant_session(org) as db:
            result = get_permit_activity_regions(db)
            assert result.total_records == int(included)
            assert result.total_jurisdictions == int(included)
    finally:
        demo_read_only.reset(token)
