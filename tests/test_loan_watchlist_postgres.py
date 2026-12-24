"""Actual restricted-role tenant isolation for independently stored research loans."""

import os

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.models.loan_watchlist import WatchlistLoan
from tests.test_sf_map_postgres import _as_org
from tests.test_sf_map_postgres import pg_scope as pg_scope

pytestmark = pytest.mark.skipif(
    not os.environ.get("TEST_POSTGRES_URL"), reason="Requires disposable migrated PostgreSQL"
)


def test_watchlist_force_rls_and_cross_tenant_denials(pg_scope):
    db, org, foreign = pg_scope
    policy = db.execute(
        text(
            "SELECT relrowsecurity,relforcerowsecurity FROM pg_class WHERE oid='watchlist_loans'::regclass"
        )
    ).one()
    assert policy.relrowsecurity and policy.relforcerowsecurity
    row = WatchlistLoan(organization_id=org, identity_key="synthetic-a", record={"synthetic": True})
    db.add(row)
    db.flush()
    identity = row.id
    assert db.query(WatchlistLoan).filter_by(id=identity).count() == 1
    with _as_org(db, foreign):
        assert db.query(WatchlistLoan).filter_by(id=identity).count() == 0
        with pytest.raises(DBAPIError), db.begin_nested():
            db.add(WatchlistLoan(organization_id=org, identity_key="synthetic-denied", record={}))
            db.flush()
    with _as_org(db, ""):
        assert db.query(WatchlistLoan).count() == 0
