"""Owned local restricted-PostgreSQL onboarding and workspace acceptance.

Explicit snapshot URL, nonce and database marker are mandatory. No schema is
created here; provision/migrate a disposable target independently. Synthetic
accounts only. Every connection proves its restricted role and physical marker.
"""
import os
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

from app.db import _set_rls_org, get_db
from app.main import app
from app.services.account_lockout import lockout
from app.services.rate_limiter import InMemoryRateLimiter, limiter
from app.utils.org_scope import RequestContext, reset_current_context, set_current_context
from tests.postgres_target_guard import validate_snapshot_test_target

URL = os.environ.get('SNAPSHOT_TEST_POSTGRES_URL')
RUN_ID = os.environ.get('SNAPSHOT_TEST_RUN_ID')
pytestmark = pytest.mark.skipif(not URL, reason='Explicit owned local snapshot PostgreSQL target required')
PASSWORD = 'SyntheticWorkspacePassword82!'


def test_pilot_signup_membership_switch_persistence_and_rls(monkeypatch):
    target = validate_snapshot_test_target(URL, RUN_ID, os.environ)
    engine = create_engine(target.url, poolclass=NullPool, echo=False, hide_parameters=True,
                           connect_args={'connect_timeout': 5, 'options': '-c statement_timeout=10000 -c lock_timeout=5000'})

    def verify(connection, _record):
        cursor = connection.cursor()
        try:
            cursor.execute('BEGIN READ ONLY')
            cursor.execute('SELECT current_database(), current_user, session_user, rolsuper, rolbypassrls FROM pg_roles WHERE rolname=current_user')
            assert cursor.fetchone() == (target.database, target.username, target.username, False, False)
            cursor.execute("SELECT shobj_description(oid, 'pg_database') FROM pg_database WHERE datname=current_database()")
            assert cursor.fetchone() == (target.marker,)
            cursor.execute("SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE oid='deals'::regclass")
            assert cursor.fetchone() == (True, True)
        finally:
            connection.rollback()
            cursor.close()

    event.listen(engine, 'connect', verify)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    event.listen(factory, 'after_begin', _set_rls_org)
    previous = app.dependency_overrides.get(get_db)

    def override():
        with factory() as db:
            yield db

    def no_external(*_args, **_kwargs):
        pytest.fail('Pilot PostgreSQL acceptance must not make external requests')

    monkeypatch.setattr('urllib.request.urlopen', no_external)
    monkeypatch.setattr('app.services.llm_client.get_default_llm_client', no_external)
    monkeypatch.setattr('app.middleware.auth_context.ALLOW_ANONYMOUS', False)
    assert isinstance(limiter, InMemoryRateLimiter)
    limiter.clear()
    lockout.clear()
    app.dependency_overrides[get_db] = override
    nonce = uuid4().hex
    try:
        with TestClient(app) as client:
            def request(method, path, token=None, **kwargs):
                headers = {'Authorization': f"Bearer {token['access_token']}"} if token else {}
                return client.request(method, '/v1' + path, headers=headers, **kwargs)

            def register(label):
                email = f'{label}-{nonce}@example.com'
                response = request('POST', '/auth/register', json={
                    'email': email, 'password': PASSWORD, 'full_name': 'Synthetic ' + label,
                    'organization_name': 'Synthetic pilot ' + label,
                })
                assert response.status_code == 201, response.text
                return response.json(), email

            admin, _ = register('owner')
            editor, email = register('analyst')
            outsider, _ = register('outsider')
            assert len({item['organization_id'] for item in (admin, editor, outsider)}) == 3
            assert request('GET', '/deals', editor).json() == []
            added = request('POST', f"/organizations/{admin['organization_id']}/members", admin,
                            json={'email': email, 'role': 'editor'})
            assert added.status_code == 201, added.text
            assert request('POST', f"/organizations/{admin['organization_id']}/members", admin,
                           json={'email': email, 'role': 'editor'}).status_code == 409
            organizations = request('GET', '/organizations/me', editor).json()
            assert {item['organization']['id'] for item in organizations} == {admin['organization_id'], editor['organization_id']}
            switched = request('POST', '/auth/switch-org', editor, json={'organization_id': admin['organization_id']})
            assert switched.status_code == 200, switched.text
            shared = switched.json()
            assert shared['role'] == 'editor' and shared['organization_id'] == admin['organization_id']
            saved = request('POST', '/deals', shared, json={
                'name': 'SYNTHETIC Columbus pilot property', 'city': 'Columbus', 'state': 'OH',
                'property_type': 'multifamily', 'units': 24, 'source': 'Synthetic acceptance fixture',
            })
            assert saved.status_code == 201, saved.text
            deal_id = saved.json()['id']
            # A separate request/session reloads committed state and underwriting.
            reloaded = request('GET', f'/deals/{deal_id}', shared)
            assert reloaded.status_code == 200 and reloaded.json()['name'] == saved.json()['name']
            assert reloaded.json()['assumptions'] == saved.json()['assumptions']
            assert reloaded.json()['outputs'] == saved.json()['outputs']
            assert request('GET', f'/deals/{deal_id}', admin).status_code == 200
            assert request('GET', f'/deals/{deal_id}', outsider).status_code == 404
            assert request('PATCH', f'/deals/{deal_id}', outsider, json={'name': 'Forbidden'}).status_code == 404
            assert request('POST', '/auth/switch-org', outsider, json={'organization_id': admin['organization_id']}).status_code == 403
            assert request('GET', '/deals', outsider).json() == []
            assert request('GET', '/deals', editor).json() == []
            # Viewer reads work, but membership does not grant write permission.
            assert request('PATCH', f"/organizations/{admin['organization_id']}/members/{editor['user_id']}", admin,
                           json={'role': 'viewer'}).status_code == 200
            viewer_response = request('POST', '/auth/switch-org', shared, json={'organization_id': admin['organization_id']})
            assert viewer_response.status_code == 200
            viewer = viewer_response.json()
            assert viewer['role'] == 'viewer'
            assert request('GET', f'/deals/{deal_id}', viewer).status_code == 200
            assert request('POST', '/deals', viewer, json={'name': 'Forbidden viewer write'}).status_code == 403
            assert request('PATCH', f'/deals/{deal_id}', viewer, json={'name': 'Forbidden viewer update'}).status_code == 403
            # SQL deliberately omits the application's tenant filter.
            context = set_current_context(RequestContext(outsider['organization_id'], outsider['user_id']))
            try:
                with factory() as db:
                    assert db.execute(text('SELECT id FROM deals WHERE id=:id'), {'id': deal_id}).first() is None
                    assert db.execute(text('UPDATE deals SET name=name WHERE id=:id'), {'id': deal_id}).rowcount == 0
                    db.rollback()
            finally:
                reset_current_context(context)
    finally:
        if previous is None:
            app.dependency_overrides.pop(get_db, None)
        else:
            app.dependency_overrides[get_db] = previous
        engine.dispose()
        limiter.clear()
        lockout.clear()
