"""Read-only, deterministic permit research using existing tenant evidence."""

import hashlib
import json
from datetime import datetime, timezone
from urllib.parse import urlsplit

from fastapi import HTTPException
from sqlalchemy import LargeBinary, String, case, cast, func, or_, select
from sqlalchemy.orm import load_only, with_expression

from app.models.brand import BrandProfile, PermitBrandMatch
from app.models.graph import (
    GraphEntity,
    GraphEntityLink,
    GraphRelationship,
    GraphRelationshipEvidence,
)
from app.models.ingestion import IngestionRun, IngestionSource, PermitRecord, RawSourceRecord
from app.schemas.investigation_brief import InvestigationBriefResponse
from app.utils.org_scope import get_org_id

MAX_BYTES = 65536
FIELDS = {
    "OBJECTID",
    "plan_number",
    "plan_name",
    "major_street",
    "status",
    "submitted",
    "approved",
    "updated",
    "geometry",
    "description",
    "project_name",
    "address",
    "approval_stage",
    "filed_at",
    "approved_at",
    "issued_at",
    "permit_number",
    "application_number",
}


def canonical(v):
    return json.dumps(v, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def safe_url(v):
    try:
        p = urlsplit(v or "")
        return (
            v
            if p.scheme in {"http", "https"} and p.netloc and not p.username and not p.password
            else None
        )
    except ValueError:
        return None


def compare_payloads(before, after):
    changed = {
        k
        for k in set(before) | set(after)
        if k not in before or k not in after or canonical(before[k]) != canonical(after[k])
    }
    return sorted(changed & FIELDS), bool(changed - FIELDS)


def safe_json_payload(value):
    """Bound parser recursion before decoding untrusted retained source JSON."""
    if type(value) is not str or len(value.encode("utf-8")) > MAX_BYTES:
        return None
    depth = 0
    quoted = escaped = False
    for character in value:
        if quoted:
            if escaped:
                escaped = False
            elif character == "\\":
                escaped = True
            elif character == '"':
                quoted = False
        elif character == '"':
            quoted = True
        elif character in "[{":
            depth += 1
            if depth > 32:
                return None
        elif character in "]}":
            depth -= 1
            if depth < 0:
                return None

    def reject_constant(_value):
        raise ValueError("nonfinite_source_number")

    try:
        payload = json.loads(value, parse_constant=reject_constant)
        if type(payload) is not dict:
            return None
        canonical(payload)
        return payload
    except (ValueError, TypeError, RecursionError, OverflowError):
        return None


def build_brief(db, permit_id):
    org = get_org_id()
    permit = db.scalar(
        select(PermitRecord)
        .options(
            load_only(
                PermitRecord.id,
                PermitRecord.source_id,
                PermitRecord.latest_raw_record_id,
                PermitRecord.external_record_id,
                PermitRecord.source_url,
                PermitRecord.permit_number,
                PermitRecord.application_number,
                PermitRecord.address,
                PermitRecord.city,
                PermitRecord.state,
                PermitRecord.status,
                PermitRecord.approval_stage,
                PermitRecord.project_name,
                raiseload=True,
            ),
            with_expression(
                PermitRecord.description, func.substr(PermitRecord.description, 1, 2000)
            ),
        )
        .where(
            PermitRecord.id == permit_id,
            PermitRecord.organization_id == org,
            PermitRecord.is_active.is_(True),
        )
    )
    if permit is None:
        raise HTTPException(404, "Permit not found")
    source = db.scalar(
        select(IngestionSource)
        .options(
            load_only(
                IngestionSource.id,
                IngestionSource.name,
                IngestionSource.record_type,
                raiseload=True,
            )
        )
        .where(IngestionSource.id == permit.source_id, IngestionSource.organization_id == org)
    )
    if source is None or source.record_type != "permit":
        raise HTTPException(404, "Permit evidence not found")
    unknowns = [
        "Publisher currentness is unknown; collection time is not publication time.",
        "Stored canonical facts have not been independently reconciled to the raw source payload in this brief.",
        "Source links provide current filing context; historical URLs are not independently retained.",
        "Counterevidence has not been independently reviewed.",
        "An application or approval does not establish a store opening.",
        "Ownership, seller motivation, financing, sale availability and investment merit are not established.",
        "Nearby property relevance and location suitability require independent verification.",
    ]
    # SQL CASE prevents oversized JSON from being transferred to the application.
    size = (
        func.octet_length(cast(RawSourceRecord.payload, String))
        if db.get_bind().dialect.name == "postgresql"
        else func.length(cast(cast(RawSourceRecord.payload, String), LargeBinary))
    )

    def raws(*conditions):
        return (
            select(
                RawSourceRecord.id,
                RawSourceRecord.received_at,
                RawSourceRecord.source_updated_at,
                RawSourceRecord.content_hash,
                case((size <= MAX_BYTES, cast(RawSourceRecord.payload, String)), else_=None).label(
                    "payload"
                ),
            )
            .join(IngestionRun, IngestionRun.id == RawSourceRecord.run_id)
            .where(
                RawSourceRecord.organization_id == org,
                RawSourceRecord.source_id == source.id,
                RawSourceRecord.external_record_id == permit.external_record_id,
                RawSourceRecord.record_type == "permit",
                IngestionRun.organization_id == org,
                IngestionRun.source_id == source.id,
                IngestionRun.status.in_(["completed", "partial"]),
                *conditions,
            )
        )

    current = (
        db.execute(raws(RawSourceRecord.id == permit.latest_raw_record_id)).mappings().first()
        if permit.latest_raw_record_id
        else None
    )
    if permit.latest_raw_record_id and current is None:
        raise HTTPException(404, "Permit evidence not found")
    previous = None
    history_truncated = False
    if current:
        older = (
            db.execute(
                raws(
                    RawSourceRecord.id != current["id"],
                    RawSourceRecord.received_at <= current["received_at"],
                )
                .order_by(RawSourceRecord.received_at.desc(), RawSourceRecord.id)
                .limit(2)
            )
            .mappings()
            .all()
        )
        if older:
            if (
                older[0]["received_at"] == current["received_at"]
                or len(older) > 1
                and older[0]["received_at"] == older[1]["received_at"]
            ):
                history_truncated = True
            else:
                previous = older[0]
    current = {**current, "payload": safe_json_payload(current["payload"])} if current else None
    previous = {**previous, "payload": safe_json_payload(previous["payload"])} if previous else None
    payload_unavailable = bool(
        current
        and type(current["payload"]) is not dict
        or previous
        and type(previous["payload"]) is not dict
    )
    kind = (
        "unavailable"
        if not current or history_truncated or payload_unavailable
        else "first_observation"
        if previous is None
        else "raw_unchanged"
    )
    changed = []
    other = False
    if kind == "raw_unchanged":
        changed, other = compare_payloads(previous["payload"], current["payload"])
        kind = "raw_changed" if changed or other else "raw_unchanged"
    summary = {
        "unavailable": "Comparable source versions are unavailable; no project change is inferred.",
        "first_observation": "One source version is available; no earlier project state is established.",
        "raw_unchanged": "Compared source payloads are unchanged.",
        "raw_changed": "Source fields changed; this alone does not establish project progress.",
    }[kind]
    if changed == ["updated"] and not other:
        summary = "Only the source updated field changed; this does not establish project progress."
    companies = db.execute(
        select(PermitBrandMatch, BrandProfile)
        .options(
            load_only(
                PermitBrandMatch.id,
                PermitBrandMatch.review_status,
                PermitBrandMatch.confidence,
                PermitBrandMatch.latest_raw_record_id,
                PermitBrandMatch.updated_at,
                raiseload=True,
            ),
            load_only(BrandProfile.id, BrandProfile.name, raiseload=True),
        )
        .join(BrandProfile, BrandProfile.id == PermitBrandMatch.brand_id)
        .where(
            PermitBrandMatch.organization_id == org,
            PermitBrandMatch.permit_id == permit.id,
            BrandProfile.organization_id == org,
        )
        .order_by(PermitBrandMatch.id)
        .limit(21)
    ).all()
    if current is None:
        unknowns.append("Canonical filing facts have no verified raw evidence in this brief.")
    related = []
    evidence_truncated = False
    graph_sources = []
    roots = list(
        db.scalars(
            select(GraphEntityLink.entity_id)
            .join(GraphEntity, GraphEntity.id == GraphEntityLink.entity_id)
            .where(
                GraphEntityLink.organization_id == org,
                GraphEntity.organization_id == org,
                GraphEntityLink.record_type == "permit",
                GraphEntityLink.record_id == permit.id,
            )
            .limit(21)
        )
    )
    edges = (
        db.scalars(
            select(GraphRelationship)
            .options(
                load_only(
                    GraphRelationship.id,
                    GraphRelationship.source_entity_id,
                    GraphRelationship.target_entity_id,
                    GraphRelationship.relationship_type,
                    GraphRelationship.is_current,
                    GraphRelationship.confidence,
                    raiseload=True,
                )
            )
            .where(
                GraphRelationship.organization_id == org,
                or_(
                    GraphRelationship.source_entity_id.in_(roots),
                    GraphRelationship.target_entity_id.in_(roots),
                ),
            )
            .order_by(GraphRelationship.id)
            .limit(21)
        ).all()
        if roots
        else []
    )
    for edge in edges[:20]:
        target = edge.target_entity_id if edge.source_entity_id in roots else edge.source_entity_id
        entity = db.scalar(
            select(GraphEntity)
            .options(
                load_only(
                    GraphEntity.id,
                    GraphEntity.display_name,
                    GraphEntity.entity_type,
                    raiseload=True,
                )
            )
            .where(GraphEntity.id == target, GraphEntity.organization_id == org)
        )
        if entity is None:
            raise HTTPException(404, "Permit evidence not found")
        evidence = list(
            db.execute(
                select(
                    GraphRelationshipEvidence.id,
                    GraphRelationshipEvidence.source_system,
                    GraphRelationshipEvidence.source_url,
                    GraphRelationshipEvidence.observed_at,
                )
                .where(
                    GraphRelationshipEvidence.organization_id == org,
                    GraphRelationshipEvidence.relationship_id == edge.id,
                )
                .order_by(GraphRelationshipEvidence.id)
                .limit(6)
            )
        )
        if len(evidence) > 5:
            evidence_truncated = True
        evidence = evidence[:5]
        endpoints = db.scalars(
            select(GraphEntity.id).where(
                GraphEntity.organization_id == org,
                GraphEntity.id.in_([edge.source_entity_id, edge.target_entity_id]),
            )
        ).all()
        if set(endpoints) != {edge.source_entity_id, edge.target_entity_id}:
            raise HTTPException(404, "Permit evidence not found")
        if entity.entity_type.value == "person" or not evidence:
            continue
        graph_sources.extend(
            dict(
                evidence_id=e.id,
                source_name=e.source_system[:255],
                url=safe_url(e.source_url),
                observed_at=e.observed_at,
                content_hash=None,
            )
            for e in evidence
        )
        related.append(
            dict(
                id=entity.id,
                name=entity.display_name[:255],
                entity_type=entity.entity_type.value,
                relationship_type=edge.relationship_type.value,
                is_current=edge.is_current,
                confidence=edge.confidence,
                evidence_ids=[e.id for e in evidence],
            )
        )
    sources = [
        dict(
            evidence_id=r["id"],
            source_name=source.name[:255],
            url=safe_url(permit.source_url),
            observed_at=r["received_at"],
            content_hash=hashlib.sha256(canonical(r["payload"])).hexdigest()
            if type(r["payload"]) is dict
            else None,
        )
        for r in [current, previous]
        if r
    ]
    sources.extend({e["evidence_id"]: e for e in graph_sources}.values())
    if not companies:
        unknowns.append(
            "No company matches returned; absence does not establish that no company is involved."
        )
    if any(m.review_status != "confirmed" for m, b in companies):
        unknowns.append(
            "Candidate company identities require review; match confidence is not investment confidence."
        )
    rejected_matches = [
        (match, brand) for match, brand in companies[:20] if match.review_status == "rejected"
    ]
    for match, brand in rejected_matches:
        review_data = {
            "match_id": match.id,
            "brand_id": brand.id,
            "review_status": match.review_status,
            "latest_raw_record_id": match.latest_raw_record_id,
            "updated_at": match.updated_at.isoformat() if match.updated_at else None,
        }
        sources.append(
            dict(
                evidence_id=match.id,
                source_name="Company match review",
                url=None,
                observed_at=match.updated_at,
                content_hash=hashlib.sha256(canonical(review_data)).hexdigest(),
            )
        )
    result = dict(
        schema_version="1",
        permit_id=permit.id,
        generated_at=datetime.now(timezone.utc),
        evidence_fingerprint="",
        title="Investigation brief",
        reference=permit.permit_number or permit.application_number or permit.external_record_id,
        location=", ".join(v for v in [permit.address, permit.city, permit.state] if v) or None,
        filing_status=permit.status,
        approval_stage=permit.approval_stage,
        observation=dict(
            kind=kind,
            changed_fields=changed,
            other_fields_changed=other,
            current_raw_id=current["id"] if current else None,
            previous_raw_id=previous["id"] if previous else None,
            observed_at=current["received_at"] if current else None,
            source_updated_at=current["source_updated_at"] if current else None,
            summary=summary,
        ),
        facts=[
            dict(
                label=label, value=str(value)[:2000], evidence_id=current["id"] if current else None
            )
            for label, value in [
                ("Stored filing status", permit.status),
                ("Stored project name", permit.project_name),
                ("Stored description", permit.description),
            ]
            if value
        ],
        companies=[
            dict(
                id=m.id,
                name=b.name,
                review_status=m.review_status,
                confidence=m.confidence,
                needs_reverification=m.latest_raw_record_id != permit.latest_raw_record_id
                or m.review_status != "confirmed",
            )
            for m, b in companies[:20]
        ],
        related_entities=related,
        hypotheses=[
            dict(
                statement="This filing may warrant a site investigation; economic significance remains unassessed.",
                basis="Stored filing and explicitly linked evidence only.",
                confidence="unassessed",
            )
        ],
        counterevidence=[
            dict(
                statement="A cited relationship is historical; it does not establish a current connection.",
                evidence_ids=item["evidence_ids"],
            )
            for item in related
            if not item["is_current"]
        ]
        + [
            dict(
                statement=f"Recorded company match for {brand.name[:255]} was rejected; do not treat company identity as confirmed.",
                evidence_ids=[match.id],
            )
            for match, brand in rejected_matches
        ],
        unknowns=unknowns,
        next_steps=[
            "Verify current filing stage and dates with the cited source.",
            "Review company identity and conflicting or historical relationship evidence.",
            "Use the existing parcel review workflow before investigating nearby sites.",
            "Confirm asset fit, rights and missing financial evidence before drawing an investment conclusion.",
        ],
        sources=sources,
        limits=dict(
            companies_truncated=len(companies) > 20,
            related_entities_truncated=len(edges) > 20 or len(roots) > 20 or evidence_truncated,
            history_truncated=history_truncated,
            payload_unavailable=payload_unavailable,
        ),
    )
    validated = InvestigationBriefResponse(**result)
    body = validated.model_dump(mode="json")
    body.pop("generated_at")
    body.pop("evidence_fingerprint")
    validated.evidence_fingerprint = hashlib.sha256(canonical(body)).hexdigest()
    return validated


def build_brief_snapshot(db, permit_id):
    """Keep authentication's transaction untouched; use one coherent read snapshot."""
    from sqlalchemy import event, text
    from sqlalchemy.orm import Session

    from app.db import _set_rls_org

    bind = db.get_bind()
    if bind.dialect.name != "postgresql":
        with db.no_autoflush:
            return build_brief(db, permit_id)
    readonly = bind.execution_options(
        isolation_level="REPEATABLE READ",
        postgresql_readonly=True,
    )
    with Session(bind=readonly, autoflush=False) as snapshot:
        event.listen(snapshot, "after_begin", _set_rls_org)
        try:
            snapshot.execute(text("SET LOCAL statement_timeout = '10s'"))
            snapshot.execute(text("SET LOCAL lock_timeout = '1s'"))
            return build_brief(snapshot, permit_id)
        finally:
            snapshot.rollback()
