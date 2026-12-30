"""Migrate and serve disposable browser-test data; never accept a database target."""
import base64
import json
import os
import secrets
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

OPERATOR_USER_ID = "11111111-1111-4111-8111-111111111111"
OPERATOR_ORG_ID = "22222222-2222-4222-8222-222222222222"
OPERATOR_SOURCE_ID = "33333333-3333-4333-8333-333333333333"
SF_VIEWER_ID = "44444444-4444-4444-8444-444444444444"
SF_ORG_ID = "55555555-5555-4555-8555-555555555555"
SF_SOURCE_ID = "66666666-6666-4666-8666-666666666666"
SF_PERMIT_ID = "88888888-8888-4888-8888-888888888888"
RETAIL_ORG_ID = "99999999-9999-4999-8999-999999999999"
PERMIT_ACTIVITY_ORG_ID = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
PERMIT_ACTIVITY_USER_ID = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"


def _seed_permit_activity_fixture(db, directory):
    """Opt-in synthetic geography; no shared fixture tenant or external acquisition."""
    import csv
    from datetime import datetime, timezone

    from app.models.ingestion import PermitRecord
    from app.models.organization import Organization
    from app.models.organization_membership import MemberRole, OrganizationMembership
    from app.models.user import User
    from app.schemas.ingestion import IngestionSourceCreate
    from app.services.ingestion.service import create_source, execute_source_run
    from app.services.security import hash_password
    from app.utils.org_scope import RequestContext, reset_current_context, set_current_context

    db.add_all([
        Organization(id=PERMIT_ACTIVITY_ORG_ID, name="SYNTHETIC permit activity workspace",
                     slug="synthetic-permit-activity"),
        User(id=PERMIT_ACTIVITY_USER_ID, email="synthetic-permit-map@example.com",
             full_name="Synthetic permit map viewer", password_hash=hash_password("E2ePermitMapOnly42!"),
             is_active=True, is_superuser=False),
    ])
    db.flush()
    db.add(OrganizationMembership(organization_id=PERMIT_ACTIVITY_ORG_ID,
                                  user_id=PERMIT_ACTIVITY_USER_ID, role=MemberRole.viewer, is_default=True))
    db.commit()
    # Distinct synthetic positions span each state instead of one co-located marker.
    groups = (
        ("TX", 164, 144, 29.5, -102.0, 12),
        ("FL", 121, 96, 26.0, -81.8, 8),
        ("CA", 28, 20, 34.0, -119.0, 4),
        ("OH", 37, 0, None, None, 0),
    )
    mappings = {"id": "source_record_id", "address": "address", "city": "city", "state": "state",
                "latitude": "latitude", "longitude": "longitude", "title": "project_name",
                "filed": "filed_at", "stage": "approval_stage"}
    token = set_current_context(RequestContext(PERMIT_ACTIVITY_ORG_ID, PERMIT_ACTIVITY_USER_ID))
    try:
        for state, count, mapped, latitude, longitude, positions in groups:
            path = Path(directory) / f"synthetic-permit-activity-{state.lower()}.csv"
            with path.open("w", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=list(mappings))
                writer.writeheader()
                for number in range(count):
                    position = number % positions if positions else 0
                    writer.writerow({
                        "id": f"SYNTHETIC-ACTIVITY-{state}-{number:03}",
                        "address": f"{number + 1} Synthetic Activity Street", "city": "Synthetic test locality",
                        "state": state, "title": f"SYNTHETIC {state} permit {number:03} - not a real filing",
                        "latitude": latitude + position * .2 if number < mapped else "",
                        "longitude": longitude + position * .25 if number < mapped else "",
                        "filed": datetime(2026, 1, 1, tzinfo=timezone.utc).isoformat(), "stage": "pre_approval",
                    })
            source = create_source(db, IngestionSourceCreate(
                key=f"synthetic-permit-activity-{state.lower()}", name="SYNTHETIC permit activity CSV",
                adapter="csv", record_type="permit", base_url=str(path), jurisdiction=f"Synthetic fixture, {state}",
                settings={"synthetic_e2e_fixture": True, "schedule_mode": "manual",
                          "schedule": {"enabled": False}, "canary_enabled": False},
                field_mappings=[{"source_field": key, "canonical_field": value}
                                for key, value in mappings.items()],
            ))
            db.commit()
            result = execute_source_run(db, source, max_pages=2)
            if result.status != "completed" or result.records_failed or result.records_inserted != count:
                raise RuntimeError(f"Synthetic permit activity ingestion failed for {state}")
        permits = db.query(PermitRecord).filter_by(organization_id=PERMIT_ACTIVITY_ORG_ID, is_active=True)
        if permits.count() != 350 or permits.filter(PermitRecord.latitude.is_not(None)).count() != 260:
            raise RuntimeError("Synthetic permit activity fixture totals do not reconcile")
        if permits.filter(PermitRecord.state == "OH", PermitRecord.latitude.is_not(None)).count():
            raise RuntimeError("Synthetic Ohio fixture must remain unmapped-only")
    finally:
        reset_current_context(token)


def _seed_retail_replay_fixture(db, directory):
    import csv
    from datetime import datetime, timezone

    from app.models.brand import BrandProfile, PermitBrandMatch
    from app.models.ingestion import PermitRecord
    from app.models.organization import Organization
    from app.models.organization_membership import MemberRole, OrganizationMembership
    from app.models.user import User
    from app.schemas.ingestion import IngestionSourceCreate
    from app.services.brand_intelligence import backfill_brand_matches_batch
    from app.services.company_catalog import ensure_company_catalog
    from app.services.ingestion.service import create_source, execute_source_run
    from app.services.security import hash_password
    from app.utils.org_scope import RequestContext, reset_current_context, set_current_context

    user = User(email="synthetic-retail-viewer@example.com", full_name="Synthetic retail viewer",
                password_hash=hash_password("E2eRetailViewerOnly42!"), is_active=True)
    db.add_all([user, Organization(id=RETAIL_ORG_ID, slug="synthetic-retail-replay",
                                  name="SYNTHETIC retail replay workspace")])
    db.flush()
    db.add(OrganizationMembership(organization_id=RETAIL_ORG_ID, user_id=user.id,
                                  role=MemberRole.viewer, is_default=True))
    db.commit()
    path = Path(directory) / "synthetic-retail.csv"
    row = {"id": "SYNTHETIC-RETAIL-001", "stage": "pre_approval", "status": "Under Review",
           "project": "Synthetic Starbucks tenant improvement", "description": "Retail build-out for Starbucks Coffee",
           "address": "100 Main St", "city": "Austin", "state": "TX",
           "filed": datetime.now(timezone.utc).isoformat()}
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(row))
        writer.writeheader()
        writer.writerow(row)
    mappings = dict(id="source_record_id", stage="approval_stage", status="status", project="project_name",
                    description="description", address="address", city="city", state="state", filed="filed_at")
    token = set_current_context(RequestContext(RETAIL_ORG_ID, user.id))
    try:
        source = create_source(db, IngestionSourceCreate(
            key="synthetic-retail-replay", name="SYNTHETIC local CSV fixture", adapter="csv",
            record_type="permit", base_url=str(path), jurisdiction="Austin, TX",
            field_mappings=[{"source_field": key, "canonical_field": value} for key, value in mappings.items()],
        ))
        db.commit()
        ingestion = execute_source_run(db, source, max_pages=1)
        assert ingestion.records_inserted == 1 and ingestion.records_failed == 0
        assert db.query(BrandProfile).filter_by(organization_id=RETAIL_ORG_ID).count() == 0
        assert db.query(PermitBrandMatch).filter_by(organization_id=RETAIL_ORG_ID).count() == 0
        permit = db.query(PermitRecord).filter_by(organization_id=RETAIL_ORG_ID).one()
        evidence_id, filed_at = permit.latest_raw_record_id, permit.filed_at
        ensure_company_catalog(db, RETAIL_ORG_ID)
        result = backfill_brand_matches_batch(db, batch_size=1)
        db.commit()
        assert result.matches_created == 1
        assert (permit.latest_raw_record_id, permit.filed_at) == (evidence_id, filed_at)
    finally:
        reset_current_context(token)


def _deny_external_sockets():
    import ipaddress
    import socket

    def loopback(host):
        if host in ("localhost", b"localhost"):
            return True
        try:
            return ipaddress.ip_address(host).is_loopback
        except ValueError:
            return False

    def audit(event, args):
        if event == "socket.getaddrinfo" and not loopback(args[0]):
            raise RuntimeError("External DNS is disabled in SF map E2E")
        if event == "socket.connect" and args[0].family in (socket.AF_INET, socket.AF_INET6):
            if not loopback(args[1][0]):
                raise RuntimeError("External connections are disabled in SF map E2E")

    sys.addaudithook(audit)


def _seed_sf_map_fixture(db):
    import hashlib
    from datetime import datetime, timezone

    from app.models.ingestion import IngestionRun, IngestionSource, PermitRecord, RawSourceRecord
    from app.models.organization import Organization
    from app.models.organization_membership import MemberRole, OrganizationMembership
    from app.models.user import User
    from app.services.security import hash_password
    from app.services.sf_geocoding import SOURCE_KEY, SOURCE_URL, request_url, save_match
    from app.utils.org_scope import RequestContext, reset_current_context, set_current_context

    db.add_all([
        Organization(id=SF_ORG_ID, name="SYNTHETIC SF map workspace", slug="synthetic-sf-map"),
        User(id=SF_VIEWER_ID, email="synthetic-sf-viewer@example.com",
             full_name="E2E Synthetic SF Viewer", password_hash=hash_password("E2eSfViewerOnly42!"),
             is_active=True, is_superuser=False),
    ])
    db.flush()
    source = IngestionSource(
        id=SF_SOURCE_ID, organization_id=SF_ORG_ID, key=SOURCE_KEY, base_url=SOURCE_URL,
        name="SYNTHETIC SF map source - no acquisition", adapter="socrata", record_type="permit",
        jurisdiction="San Francisco, CA", is_active=True,
        settings={"synthetic_e2e_fixture": True, "schedule_mode": "manual",
                  "collection_interval_minutes": 1440, "retry_interval_minutes": 360,
                  "collection_sla_hours": 24,
                  "schedule": {"enabled": False}, "canary_enabled": False},
    )
    db.add(source)
    db.add(OrganizationMembership(organization_id=SF_ORG_ID, user_id=SF_VIEWER_ID,
                                  role=MemberRole.viewer, is_default=True))
    db.flush()
    now = datetime.now(timezone.utc)
    run = IngestionRun(organization_id=SF_ORG_ID, source_id=source.id, status="completed",
                       trigger="manual", completed_at=now, records_seen=1, records_inserted=1,
                       parameters={"synthetic_e2e_fixture": True, "no_acquisition": True})
    db.add(run)
    db.flush()
    payload = {"fixture": "synthetic-sf-map", "record_id": "SYNTHETIC-SF-MAP-001"}
    raw = RawSourceRecord(
        id="77777777-7777-4777-8777-777777777777", organization_id=SF_ORG_ID,
        source_id=source.id, run_id=run.id, external_record_id="SYNTHETIC-SF-MAP-001",
        record_type="permit", content_hash=hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest(),
        payload=payload, received_at=now,
    )
    db.add(raw)
    db.flush()
    permit = PermitRecord(
        id=SF_PERMIT_ID, organization_id=SF_ORG_ID, source_id=source.id,
        latest_raw_record_id=raw.id, external_record_id="SYNTHETIC-SF-MAP-001",
        normalization_hash="e" * 64, project_name="SYNTHETIC SF map filing - not a real project",
        address="100 MARKET ST", city="San Francisco", state="CA", postal_code="94103",
        approval_stage="pre_approval", is_active=True, source_url="https://data.sf.gov/d/i98e-djp9",
    )
    db.add(permit)
    db.flush()
    response = {"result": {"addressMatches": [{
        "matchedAddress": "100 MARKET ST, SAN FRANCISCO, CA, 94103",
        "addressComponents": {"city": "SAN FRANCISCO", "state": "CA", "zip": "94103"},
        "coordinates": {"x": -122.4, "y": 37.79},
    }]}}
    token = set_current_context(RequestContext(SF_ORG_ID, SF_VIEWER_ID))
    try:
        if not save_match(db, permit, response, request_url(permit, source)):
            raise RuntimeError("Synthetic SF map fixture validation failed")
        if permit.latitude is not None or permit.longitude is not None:
            raise RuntimeError("Synthetic SF source coordinates must remain unknown")
        db.commit()
    finally:
        reset_current_context(token)


def main():
    sf_map_enabled = os.environ.get("RUN_SF_MAP_E2E") == "1"
    research_enabled = os.environ.get("RUN_RESEARCH_E2E") == "1"
    permit_activity_enabled = os.environ.get("RUN_PERMIT_ACTIVITY_MAP_E2E") == "1"
    research_coverage_enabled = os.environ.get("RUN_RESEARCH_COVERAGE_E2E") == "1"
    password_recovery_enabled = os.environ.get("RUN_PASSWORD_RECOVERY_E2E") == "1"
    api_port = int(os.environ.get("E2E_API_PORT") or "8000")
    web_port = int(os.environ.get("E2E_WEB_PORT") or "8080")
    if not all(1 <= port <= 65535 for port in (api_port, web_port)):
        raise ValueError("E2E_API_PORT and E2E_WEB_PORT must be valid TCP ports")
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root))
    with TemporaryDirectory(prefix="buildsignals-browser-workflows-") as directory:
        # Override inherited service credentials before importing the application.
        os.environ.update({
            "DATABASE_URL": f"sqlite:///{directory}/workflows.db",
            "SECRET_KEY": secrets.token_urlsafe(48),
            "ENVIRONMENT": "development",
            "ALLOW_ANONYMOUS": "false",
            "REFRESH_COOKIE_SECURE": "false",
            "REFRESH_COOKIE_SAMESITE": "lax",
            "REFRESH_COOKIE_NAME": "bs_local_workflow",
            "CORS_ALLOWED_ORIGINS": f"http://localhost:{web_port}",
            "REGISTER_RATE_LIMIT": "100000",
            "LOGIN_RATE_LIMIT": "100000",
            "REFRESH_RATE_LIMIT": "100000",
            "GLOBAL_RATE_LIMIT": "1000000",
            "MFA_ACTIVE_KEY_ID": "local-browser-test",
            "MFA_ENCRYPTION_KEYS": json.dumps({
                "local-browser-test": base64.urlsafe_b64encode(secrets.token_bytes(32)).decode(),
            }),
            "MFA_ALLOW_LEGACY_PLAINTEXT": "false",
            "SENTRY_DSN": "",
            "RESEND_API_KEY": "",
            "OPENROUTER_API_KEY": "",
            "AGENT_RESEARCH_API_ENABLED": "true" if research_enabled else "false",
            "AGENT_RESEARCH_CONTEXT_ENABLED": "true" if research_enabled else "false",
            "AGENT_RESEARCH_DAILY_RUN_LIMIT": "1" if research_enabled else "0",
            "AGENT_RESEARCH_PYTHON": sys.executable if research_enabled else "",
            "REDIS_URL": "",
            "SF_DERIVED_LOCATIONS_ENABLED": "true" if sf_map_enabled else "false",
            "DEMO_ENABLED": "true",
            "INTERNAL_OPERATIONS_USER_IDS": OPERATOR_USER_ID,
        })
        if (sf_map_enabled or research_enabled or permit_activity_enabled or password_recovery_enabled
                or research_coverage_enabled
                or os.environ.get("RUN_PILOT_WORKSPACE_E2E") == "1"
                or os.environ.get("RUN_PROPERTY_INTAKE_E2E") == "1"
                or os.environ.get("RUN_PROPERTY_BUY_BOX_E2E") == "1"
                or os.environ.get("RUN_PROPERTY_EVIDENCE_E2E") == "1"
                or os.environ.get("RUN_PROPERTY_REVIEW_E2E") == "1"
                or os.environ.get("RUN_PROPERTY_BRIEF_E2E") == "1"
                or os.environ.get("RUN_CRITERIA_E2E") == "1"
                or os.environ.get("RUN_PARCEL_USE_E2E") == "1"
                or os.environ.get("RUN_COVERAGE_MAP_E2E") == "1"):
            _deny_external_sockets()
        if research_enabled:
            os.environ["OPENROUTER_API_KEY"] = "synthetic-no-provider-call"
        import uvicorn
        from alembic.config import Config

        from alembic import command

        config = Config(str(root / "alembic.ini"))
        config.set_main_option("script_location", str(root / "alembic"))
        command.upgrade(config, "head")
        from app.db import SessionLocal, engine
        from app.main import app
        from app.models.ingestion import IngestionSource
        from app.models.organization import Organization
        from app.models.organization_membership import MemberRole, OrganizationMembership
        from app.models.user import User
        from app.services.demo_seed import seed_demo
        from app.services.security import hash_password
        from tests.demo_fixtures import create_snapshot

        if password_recovery_enabled:
            from app.services import email_service

            email_service.email_service = email_service.UnavailableEmailService()

        if research_enabled:
            from app.services import research_service
            from e2e.research_fixture import offline_research

            research_service.run_research_process = offline_research

        snapshot_dir = os.environ.get("DEMO_TEST_SNAPSHOT_DIR")
        if snapshot_dir:
            snapshots = [Path(snapshot_dir) / f"columbus-{kind}-20240{month}-live.db"
                         for kind in ("commercial", "site") for month in (1, 2, 3)]
        else:
            snapshot = Path(directory) / "demo-snapshot.db"
            create_snapshot(snapshot)
            snapshots = [snapshot]
        with SessionLocal() as db:
            seed_demo(db, snapshots)
            db.add_all([
                Organization(id=OPERATOR_ORG_ID, name="SYNTHETIC E2E operator workspace",
                             slug="synthetic-e2e-operator"),
                User(id=OPERATOR_USER_ID, email="synthetic-operator@example.com",
                     full_name="E2E Synthetic Operator", password_hash=hash_password("E2eOperatorOnly42!"),
                     is_active=True, is_superuser=False),
            ])
            db.flush()
            db.add_all([
                OrganizationMembership(organization_id=OPERATOR_ORG_ID, user_id=OPERATOR_USER_ID,
                                       role=MemberRole.admin, is_default=True),
                IngestionSource(id=OPERATOR_SOURCE_ID, organization_id=OPERATOR_ORG_ID,
                                key="e2e_operator_synthetic_fixture",
                                name="SYNTHETIC E2E source fixture - no ingestion",
                                adapter="json_api", record_type="permit", is_active=False,
                                jurisdiction="Synthetic fixture only",
                                base_url="https://synthetic-e2e.invalid/never-fetch",
                                settings={"synthetic_e2e_fixture": True, "schedule": {"enabled": False}}),
            ])
            db.commit()
            _seed_retail_replay_fixture(db, directory)
            if sf_map_enabled:
                _seed_sf_map_fixture(db)
            if os.environ.get("RUN_PARCEL_USE_E2E") == "1":
                from e2e.parcel_use_fixture import seed_parcel_use_fixture

                seed_parcel_use_fixture(db, OPERATOR_ORG_ID, OPERATOR_USER_ID)
            if os.environ.get("RUN_COVERAGE_MAP_E2E") == "1":
                from e2e.coverage_map_fixture import seed_coverage_map_fixture

                seed_coverage_map_fixture(db, OPERATOR_ORG_ID, OPERATOR_USER_ID, directory)
            if permit_activity_enabled:
                _seed_permit_activity_fixture(db, directory)
            if research_coverage_enabled:
                from e2e.research_coverage_fixture import install_research_coverage_fixture

                install_research_coverage_fixture(app, db, directory)

        try:
            uvicorn.run(app, host="127.0.0.1", port=api_port, log_level="warning")
        finally:
            engine.dispose()


if __name__ == "__main__":
    main()
