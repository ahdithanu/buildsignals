"""Opt-in disposable SQLite CSV fixture; never imported by the product application."""
import csv
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from fastapi import Depends, HTTPException
from sqlalchemy import inspect, select

from app.db import get_db
from app.models.organization import Organization
from app.models.organization_membership import MemberRole, OrganizationMembership
from app.models.user import User
from app.schemas.ingestion import IngestionSourceCreate
from app.services.ingestion.service import create_source, execute_source_run
from app.services.security import hash_password
from app.utils.auth_deps import get_current_user
from app.utils.org_scope import RequestContext, reset_current_context, set_current_context

PASSWORD = 'E2eResearchCoverage42!'


def _identity(width):
    return tuple(str(uuid5(NAMESPACE_URL, f'research-coverage/{width}/{kind}'))
                 for kind in ('organization', 'user'))


def _ingest(db, directory, org_id, user_id, state, number):
    token = set_current_context(RequestContext(org_id, user_id))
    try:
        key = f'synthetic-research-{state.lower()}-{number:02}'
        path = Path(directory) / f'{org_id}-{key}.csv'
        mappings = dict(id='source_record_id', address='address', city='city', state='state',
                        title='project_name', filed='filed_at', stage='approval_stage',
                        latitude='latitude', longitude='longitude')
        with path.open('w', newline='') as stream:
            writer = csv.DictWriter(stream, fieldnames=list(mappings))
            writer.writeheader()
            for row in range(2):
                writer.writerow(dict(
                    id=f'{key}-{row}', address=f'{row + 1} Synthetic Coverage Street',
                    city='Synthetic locality, not a metro join', state=state,
                    title=f'SYNTHETIC research coverage {state} {number:02} {row}',
                    filed=datetime.now(timezone.utc).isoformat() if row == 0 else '',
                    stage='pre_approval', latitude=30 if row == 0 else '',
                    longitude=-90 if row == 0 else '',
                ))
        source = create_source(db, IngestionSourceCreate(
            key=key, name='SYNTHETIC local CSV research coverage', adapter='csv',
            record_type='permit', base_url=str(path), jurisdiction=f'Synthetic {state} district {number:02}',
            settings={'synthetic_e2e_fixture': True, 'schedule_mode': 'manual',
                      'schedule': {'enabled': False}, 'canary_enabled': False},
            field_mappings=[{'source_field': key, 'canonical_field': value}
                            for key, value in mappings.items()],
        ))
        db.commit()
        run = execute_source_run(db, source, max_pages=1)
        if run.status != 'completed' or run.records_inserted != 2 or run.records_failed:
            raise RuntimeError('Synthetic research coverage CSV intake did not reconcile')
    finally:
        reset_current_context(token)


def install_research_coverage_fixture(app, db, directory):
    if db.bind.dialect.name != 'sqlite' or Path(db.bind.url.database).parent != Path(directory):
        raise RuntimeError('Research fixture requires its owned temporary SQLite database')
    identities = dict(_identity(width) for width in (1440, 390))
    for width in (1440, 390):
        org_id, user_id = _identity(width)
        db.add_all([
            Organization(id=org_id, slug=f'synthetic-research-{width}', name='SYNTHETIC research coverage'),
            User(id=user_id, email=f'synthetic-research-{width}@example.com',
                 full_name='Synthetic research viewer', password_hash=hash_password(PASSWORD),
                 is_active=True, is_superuser=False),
        ])
        db.flush()
        db.add(OrganizationMembership(organization_id=org_id, user_id=user_id,
                                      role=MemberRole.viewer, is_default=True))
        db.commit()
        for state in ('CA', 'FL', 'TX'):
            for number in range(10):
                _ingest(db, directory, org_id, user_id, state, number)
        from app.models.ingestion import PermitRecord

        permits = db.query(PermitRecord).filter_by(organization_id=org_id, is_active=True)
        if (permits.count() != 60 or permits.filter(PermitRecord.filed_at.is_(None)).count() != 30
                or permits.filter(PermitRecord.latitude.is_(None),
                                  PermitRecord.longitude.is_(None)).count() != 30):
            raise RuntimeError('Synthetic research fixture lost undated or unlocated records')

    def fixture_access(principal=Depends(get_current_user)):
        if identities.get(principal['org_id']) != principal['user_id']:
            raise HTTPException(403, 'Synthetic fixture identity required')
        return principal

    @app.get('/v1/__e2e/research-coverage/business-state', include_in_schema=False)
    def business_state(principal=Depends(fixture_access), session=Depends(get_db)):
        # Include every tenant-owned business table, not auth/session bookkeeping.
        from app.db import Base

        result = {}
        available = set(inspect(session.bind).get_table_names())
        for table in Base.metadata.sorted_tables:
            if table.name not in available or 'organization_id' not in table.c:
                continue
            if table.name in {'organization_memberships'}:
                continue
            rows = session.execute(select(table).where(table.c.organization_id == principal['org_id'])).all()
            serialized = sorted(json.dumps(list(row), default=str, sort_keys=True) for row in rows)
            result[table.name] = {'count': len(rows), 'digest': hashlib.sha256(
                json.dumps(serialized).encode()).hexdigest()}
        return result

    @app.post('/v1/__e2e/research-coverage/intake', include_in_schema=False)
    def intake(principal=Depends(fixture_access), session=Depends(get_db)):
        from app.models.ingestion import IngestionSource

        org_id = principal['org_id']
        if session.query(IngestionSource).filter_by(
                organization_id=org_id, key='synthetic-research-ny-00').first():
            raise HTTPException(409, 'Synthetic fourth-state intake already consumed')
        _ingest(session, directory, org_id, principal['user_id'], 'NY', 0)
        return {'inserted': 2, 'state': 'NY', 'jurisdictions_added': 1}
