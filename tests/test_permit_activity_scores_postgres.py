"""Opt-in real restricted-role PostgreSQL proof for the filing aggregate."""
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from sqlalchemy import select, text

from app.models.ingestion import IngestionSource, PermitRecord
from app.services.demo_access import demo_read_only
from app.services.permit_activity_scores import get_permit_activity_scores
from tests.research_postgres_support import URL, tenant_session
from tests.test_map_coverage import inventory_writer

pytestmark = pytest.mark.skipif(not URL, reason="Dedicated disposable snapshot PostgreSQL URL not set")


def test_actual_pg_json_filter_dates_readonly_and_cross_tenant_rls():
    now = datetime(2026, 12, 7, 12, tzinfo=timezone.utc)
    own, foreign = str(uuid4()), str(uuid4())
    with tenant_session(own) as db:
        add = inventory_writer(db, own)
        for index in range(125):
            add(jurisdiction="Synthetic Tampa", filed_at=now if index < 25 else now - timedelta(days=181),
                latitude=None, longitude=None)
        add(jurisdiction="Synthetic Tampa", filed_at=None)
        add(jurisdiction="Synthetic Tampa", filed_at=now + timedelta(seconds=1))
        context = add(jurisdiction="Context", filed_at=now)
        # A separate context source, not a false classification of the main source.
        source = IngestionSource(organization_id=own, key="context", name="Context", adapter="manual",
                                 record_type="permit", settings={"context_only": True})
        db.add(source)
        db.flush()
        context.source_id = source.id
        db.commit()
    with tenant_session(foreign) as db:
        row = inventory_writer(db, foreign)(jurisdiction="FOREIGN_SECRET", filed_at=now)
        foreign_id = row.id
        db.commit()
    token = demo_read_only.set(True)
    try:
        with tenant_session(own) as db:
            assert db.scalar(text("SHOW transaction_read_only")) == "on"
            assert db.execute(text("SELECT rolsuper,rolbypassrls FROM pg_roles WHERE rolname=current_user")).one() == (False, False)
            assert db.scalar(select(PermitRecord.id).where(PermitRecord.id == foreign_id)) is None
            result = get_permit_activity_scores(db, now=now)
            assert len(result.items) == 1
            assert result.items[0].model_dump() == dict(state="FL", jurisdiction="Synthetic Tampa",
                total=127, dated=125, recent=25, undated=1, future_dated=1,
                score=20.0, status="available")
            assert db.scalar(text("SHOW transaction_read_only")) == "on"
            assert not db.new and not db.dirty and not db.deleted
        with tenant_session(foreign) as db:
            assert [item.jurisdiction for item in get_permit_activity_scores(db, now=now).items] == ["FOREIGN_SECRET"]
    finally:
        demo_read_only.reset(token)


@pytest.mark.parametrize("flag,included", [(None, True), (False, True), (True, False),
    ("false", False), ("garbage", False), ({}, False), ([], False), (0, False), (1, False)])
def test_actual_pg_context_types_and_whitespace_agree_with_sqlite(flag, included):
    org = str(uuid4())
    now = datetime(2026, 12, 7, 12, tzinfo=timezone.utc)
    with tenant_session(org) as db:
        add = inventory_writer(db, org)
        row = add(state="\tFL\n", jurisdiction="\tTampa\n", filed_at=now)
        add(jurisdiction="\t\n", filed_at=now)
        db.get(IngestionSource, row.source_id).settings = {"context_only": flag}
        db.commit()
    token = demo_read_only.set(True)
    try:
        with tenant_session(org) as db:
            result = get_permit_activity_scores(db, now=now)
            assert bool(result.items) is included
            if included:
                rows = {row.jurisdiction: row for row in result.items}
                assert rows["Tampa"].score == 100
                assert rows["__unknown__"].score is None
    finally:
        demo_read_only.reset(token)
