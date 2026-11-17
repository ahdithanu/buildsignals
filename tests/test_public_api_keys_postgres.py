"""Public API key authentication under real PostgreSQL row-level security.

An API key request arrives with no tenant context: the key itself is what
identifies the organization. `organization_api_keys` is tenant-isolated, so the
lookup must be able to see exactly the one row whose hash was presented, and the
rest of the request must then run as that key's organization.

Skips unless TEST_POSTGRES_URL is set (CI sets it, as a non-superuser role with
`alembic upgrade head` applied). SQLite has no RLS, so the ordinary suite
cannot see any of this.
"""
from __future__ import annotations

import os
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

import app.models  # noqa: F401
from app import db as app_db
from app.models.api_key import OrganizationApiKey
from app.models.deal import Deal
from app.services.api_key_service import (
    authenticate_api_key,
    generate_api_key,
    hash_api_key,
    serialize_scopes,
)

POSTGRES_URL = os.environ.get("TEST_POSTGRES_URL")

pytestmark = pytest.mark.skipif(
    not POSTGRES_URL, reason="TEST_POSTGRES_URL not set; skipping Postgres API key tests",
)

STAMP = "2026-09-01 12:00:00+00"


@pytest.fixture(scope="module")
def pg_sessions():
    engine = create_engine(POSTGRES_URL, future=True, poolclass=NullPool)
    with engine.connect() as connection:
        role = connection.execute(
            text("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user")
        ).one()
        assert not role.rolsuper and not role.rolbypassrls, "RLS tests require a restricted role"
    factory = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    # The production hook is registered on app.db.SessionLocal; attach the very
    # same function here so these sessions behave like request sessions.
    event.listen(factory, "after_begin", app_db._set_rls_org)
    yield factory
    engine.dispose()


def _seed_org_with_key_and_deal(factory, *, expires_in_days: int = 30, revoked: bool = False):
    org_id = str(uuid.uuid4())
    secret = generate_api_key()
    deal_id = str(uuid.uuid4())
    session = factory()
    try:
        session.execute(
            text("INSERT INTO organizations (id, name, slug, created_at, updated_at) "
                 "VALUES (:id, :n, :s, :t, :t)"),
            {"id": org_id, "n": f"Org {org_id}", "s": org_id, "t": STAMP},
        )
        session.commit()
        session.execute(text("SELECT set_config('app.current_org', :o, true)"), {"o": org_id})
        now = datetime.now(timezone.utc)
        session.add(OrganizationApiKey(
            organization_id=org_id,
            name="Integration",
            key_hash=hash_api_key(secret),
            key_prefix=secret[:18],
            scopes=serialize_scopes(["read"]),
            expires_at=now + timedelta(days=expires_in_days),
            revoked_at=now if revoked else None,
        ))
        session.execute(
            text("INSERT INTO deals (id, name, organization_id, status, created_at, updated_at) "
                 "VALUES (:id, 'Key deal', :o, 'new', :t, :t)"),
            {"id": deal_id, "o": org_id, "t": STAMP},
        )
        session.commit()
    finally:
        session.close()
    return org_id, secret, deal_id


def test_api_key_authenticates_without_a_prior_tenant_context(pg_sessions):
    org_id, secret, _deal_id = _seed_org_with_key_and_deal(pg_sessions)
    session = pg_sessions()
    try:
        api_key = authenticate_api_key(session, secret=secret)

        assert api_key is not None
        assert api_key.organization_id == org_id
        assert api_key.last_used_at is not None
    finally:
        session.close()


def test_request_reads_the_key_organizations_rows_after_authentication(pg_sessions):
    org_id, secret, deal_id = _seed_org_with_key_and_deal(pg_sessions)
    _other_org, _other_secret, other_deal_id = _seed_org_with_key_and_deal(pg_sessions)
    session = pg_sessions()
    try:
        api_key = authenticate_api_key(session, secret=secret)
        assert api_key is not None

        # authenticate commits; this is a new transaction on the same request session.
        visible = {row.id for row in session.query(Deal.id).all()}

        assert deal_id in visible
        assert other_deal_id not in visible
        assert api_key.organization_id == org_id
    finally:
        session.close()


def test_unauthenticated_session_cannot_list_api_keys(pg_sessions):
    _seed_org_with_key_and_deal(pg_sessions)
    session = pg_sessions()
    try:
        assert session.query(OrganizationApiKey).count() == 0
    finally:
        session.close()


def test_wrong_secret_reveals_no_key_and_grants_no_tenant(pg_sessions):
    _org_id, _secret, deal_id = _seed_org_with_key_and_deal(pg_sessions)
    session = pg_sessions()
    try:
        assert authenticate_api_key(session, secret=generate_api_key()) is None
        assert session.query(OrganizationApiKey).count() == 0
        assert deal_id not in {row.id for row in session.query(Deal.id).all()}
    finally:
        session.close()


@pytest.mark.parametrize("seed", [{"revoked": True}, {"expires_in_days": -1}])
def test_revoked_or_expired_key_grants_no_tenant(pg_sessions, seed):
    _org_id, secret, deal_id = _seed_org_with_key_and_deal(pg_sessions, **seed)
    session = pg_sessions()
    try:
        assert authenticate_api_key(session, secret=secret) is None
        assert deal_id not in {row.id for row in session.query(Deal.id).all()}
    finally:
        session.close()
