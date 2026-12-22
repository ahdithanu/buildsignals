"""Explicit synthetic local fixtures; no source capture or investment ground truth."""

import hashlib
import json
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from app.models.brand import BrandProfile, PermitBrandMatch
from app.models.graph import (
    GraphEntity,
    GraphEntityLink,
    GraphRelationship,
    GraphRelationshipEvidence,
)
from app.models.ingestion import IngestionRun, IngestionSource, PermitRecord, RawSourceRecord
from app.models.organization import Organization
from app.models.organization_membership import MemberRole, OrganizationMembership
from app.models.user import User
from app.services.security import hash_password
from app.utils.org_scope import RequestContext, reset_current_context, set_current_context

PASSWORD = "LocalBriefTestPass42!"


def seed_brief(db, *, with_user=True, demo=False, versions=2):
    org, user, permit_id, source_id, run_id = (str(uuid4()) for _ in range(5))
    if demo:
        from app.services.demo_access import DEMO_ORG_ID, DEMO_USER_ID

        org, user = DEMO_ORG_ID, DEMO_USER_ID
    token = set_current_context(RequestContext(org, user))
    try:
        db.add(Organization(id=org, name="Synthetic brief fixture", slug="brief-" + org))
        email = "brief-" + user + "@example.com"
        if with_user:
            db.add(
                User(
                    id=user,
                    email=email,
                    full_name="Local brief viewer",
                    password_hash=hash_password(PASSWORD),
                    is_active=True,
                )
            )
        db.flush()
        if with_user:
            db.add(
                OrganizationMembership(
                    organization_id=org, user_id=user, role=MemberRole.viewer, is_default=True
                )
            )
        db.add(
            IngestionSource(
                id=source_id,
                organization_id=org,
                key="brief-fixture-" + org,
                name="Synthetic local filing source",
                adapter="arcgis",
                record_type="permit",
                base_url="https://example.invalid/fixtures",
                is_active=True,
            )
        )
        db.flush()
        db.add(
            IngestionRun(id=run_id, organization_id=org, source_id=source_id, status="completed")
        )
        db.flush()
        now = datetime.now(timezone.utc)
        raw_ids = []
        for index in range(versions):
            payload = {
                "application_number": "BRIEF-LOCAL-001",
                "description": "Synthetic coffee tenant application",
                "status": "In Review",
                "updated": 100 + index,
            }
            encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
            raw_id = str(uuid4())
            raw_ids.append(raw_id)
            db.add(
                RawSourceRecord(
                    id=raw_id,
                    organization_id=org,
                    source_id=source_id,
                    run_id=run_id,
                    external_record_id="BRIEF-LOCAL-001",
                    record_type="permit",
                    payload=payload,
                    content_hash=hashlib.sha256(encoded).hexdigest(),
                    received_at=now - timedelta(minutes=versions - index),
                )
            )
        db.flush()
        db.add(
            PermitRecord(
                id=permit_id,
                organization_id=org,
                source_id=source_id,
                latest_raw_record_id=raw_ids[-1],
                external_record_id="BRIEF-LOCAL-001",
                application_number="BRIEF-LOCAL-001",
                normalization_hash="0" * 64,
                status="In Review",
                approval_stage="pre_approval",
                description="Synthetic coffee tenant application",
                project_name="Synthetic local project",
                address="100 Local Test Way",
                city="Test City",
                state="TX",
                source_url="https://example.invalid/filings/BRIEF-LOCAL-001",
                is_active=True,
            )
        )
        brand_id = str(uuid4())
        db.add(
            BrandProfile(
                id=brand_id,
                organization_id=org,
                key="synthetic-coffee",
                name="Synthetic Coffee",
                normalized_name="synthetic coffee",
            )
        )
        db.flush()
        db.add(
            PermitBrandMatch(
                organization_id=org,
                permit_id=permit_id,
                brand_id=brand_id,
                first_raw_record_id=raw_ids[0],
                latest_raw_record_id=raw_ids[-1],
                review_status="candidate",
                confidence=0.91,
                matched_alias="Synthetic Coffee",
                matched_field="description",
                excerpt="Synthetic example, not a confirmed opening",
                detector_version="local-fixture",
            )
        )
        root_id, related_id, relationship_id, evidence_id = (str(uuid4()) for _ in range(4))
        db.add_all(
            [
                GraphEntity(
                    id=root_id,
                    organization_id=org,
                    entity_type="permit",
                    display_name="Synthetic permit",
                    normalized_name="synthetic permit",
                ),
                GraphEntity(
                    id=related_id,
                    organization_id=org,
                    entity_type="developer",
                    display_name="Synthetic Developer",
                    normalized_name="synthetic developer",
                ),
            ]
        )
        db.flush()
        db.add(
            GraphEntityLink(
                organization_id=org, entity_id=root_id, record_type="permit", record_id=permit_id
            )
        )
        db.add(
            GraphRelationship(
                id=relationship_id,
                organization_id=org,
                source_entity_id=root_id,
                target_entity_id=related_id,
                relationship_type="developed_by",
                confidence=0.8,
                is_current=False,
            )
        )
        db.flush()
        db.add(
            GraphRelationshipEvidence(
                id=evidence_id,
                organization_id=org,
                relationship_id=relationship_id,
                source_system="Synthetic local filing source",
                source_id=raw_ids[-1],
                source_url="https://example.invalid/fixtures/evidence",
                observed_at=now,
            )
        )
        db.flush()
        return dict(
            organization_id=org,
            user_id=user,
            email=email,
            password=PASSWORD,
            permit_id=permit_id,
            source_id=source_id,
            run_id=run_id,
            previous_raw_id=raw_ids[0],
            raw_id=raw_ids[-1],
            graph_evidence_id=evidence_id,
            relationship_id=relationship_id,
        )
    finally:
        reset_current_context(token)
