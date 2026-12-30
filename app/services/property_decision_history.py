"""Atomic tenant-private decision snapshots; no customer aggregation or learning."""

import hashlib
import json
from datetime import datetime, timezone
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy.orm import load_only

from app.models.property_decision import PropertyDecisionEvent
from app.schemas.property_decision import PropertyDecisionHistory, PropertyDecisionSummary
from app.schemas.property_review import PropertyReviewResponse
from app.services.property_brief import markdown as brief_markdown
from app.services.property_brief import safe_text
from app.services.property_brief import view as brief_view
from app.services.property_evidence import fingerprint, property_or_404

METHOD = "property-decision-v1"
SCHEMA = "property-decision-snapshot-v1"
MAX_SNAPSHOT_BYTES = 2_000_000
STALE_BASIS = (
    "Property evidence, criteria or review changed. Refresh the decision basis before saving."
)


def canonical(value):
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )


def sha(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def basis_fingerprint(brief, organization_id, property_id):
    # Technical read-contract labels differ between a read-only displayed view
    # and the locked write transaction. Every decision-bearing value stays bound.
    data = brief.model_dump(mode="json", exclude={"snapshot_fingerprint"})
    data["evidence"].pop("snapshot_fingerprint")
    data["evidence"].pop("read_contract")
    return fingerprint(
        {
            "method": "property-decision-basis-v1",
            "organization_id": organization_id,
            "property_id": property_id,
            "brief": data,
        }
    )


def locked_basis(db, org, property_id):
    # Shared org lock excludes criteria changes (including absent-row creation).
    # Property lock is also used by every evidence create/withdraw operation.
    property_or_404(db, org, property_id, lock=True)
    return brief_view(db, org, property_id, "transaction_locked_decision_capture")


def existing_request(db, org, property_id, key, request_hash):
    record = (
        db.query(PropertyDecisionEvent)
        .filter_by(
            organization_id=org,
            property_id=property_id,
            idempotency_key=key,
        )
        .first()
    )
    if record is not None and record.request_sha256 != request_hash:
        raise HTTPException(409, "This decision request key was already used for different input")
    return record


def request_identity(payload, actor):
    return fingerprint({"actor_id": actor, "request": payload.model_dump(mode="json")})


def store_event(db, principal, property_id, payload, saved, basis, request_hash):
    capture = payload.decision_capture
    org = principal["org_id"]
    if capture and capture.supersedes_event_id:
        original = (
            db.query(PropertyDecisionEvent)
            .filter_by(
                organization_id=org,
                property_id=property_id,
                id=capture.supersedes_event_id,
            )
            .first()
        )
        if original is None:
            raise HTTPException(404, "Prior property decision not found")
        if original.review_version >= saved.version:
            raise HTTPException(409, "A correction must reference an earlier decision")
    now = datetime.now(timezone.utc)
    event_id = str(uuid4())
    capture_basis = "displayed_basis_confirmed" if capture else "server_current_at_save"
    decision = {
        "id": event_id,
        "organization_id": org,
        "property_id": property_id,
        "actor_id": principal["user_id"],
        "recorded_at": now.isoformat(),
        "review_version": saved.version,
        "review_status": saved.status,
        "acquisition_decision": capture.acquisition_decision if capture else None,
        "rationale": capture.rationale if capture and capture.rationale is not None else saved.note,
        "investment_thesis": capture.investment_thesis if capture else None,
        "reason_codes": capture.reason_codes if capture else [],
        "supersedes_event_id": capture.supersedes_event_id if capture else None,
        "capture_basis": capture_basis,
    }
    snapshot = {
        "schema_version": SCHEMA,
        "method": METHOD,
        "decision": decision,
        "review": saved.model_dump(mode="json"),
        "basis_fingerprint": basis_fingerprint(basis, org, property_id),
        "evidence_fingerprint": basis.evidence.snapshot_fingerprint,
        "basis_before_decision": basis.model_dump(mode="json"),
        "limitations": [
            "Private analyst decision, not verified property facts or an investment recommendation.",
            "Saved does not imply pursue; explicit acquisition intent may be absent.",
            "Server-current capture does not attest that this basis was displayed to a legacy caller.",
            "Recorded timestamp is capture time, not a backdated historical knowledge claim.",
        ],
    }
    encoded = canonical(snapshot)
    if len(encoded.encode("utf-8")) > MAX_SNAPSHOT_BYTES:
        raise HTTPException(409, "Decision evidence is too large to freeze; no review was saved")
    snapshot_hash = sha(encoded)
    rendered = "\n".join(
        [
            "# Private acquisition decision record",
            "",
            f"Snapshot SHA-256: {snapshot_hash}",
            f"Recorded at: {safe_text(decision['recorded_at'])}",
            f"Review disposition: {safe_text(saved.status)}",
            f"Explicit acquisition decision: {safe_text(decision['acquisition_decision'])}",
            f"Rationale: {safe_text(decision['rationale'])}",
            f"Investment thesis: {safe_text(decision['investment_thesis'])}",
            f"Reason codes: {safe_text(', '.join(decision['reason_codes']))}",
            f"Supersedes decision: {safe_text(decision['supersedes_event_id'])}",
            f"Capture basis: {safe_text(capture_basis)}",
            "",
            "The following brief is the frozen basis before this decision, not current evidence.",
            "",
            brief_markdown(basis),
        ]
    )
    record = PropertyDecisionEvent(
        id=event_id,
        organization_id=org,
        property_id=property_id,
        actor_id=principal["user_id"],
        recorded_at=now,
        review_version=saved.version,
        review_status=saved.status,
        acquisition_decision=decision["acquisition_decision"],
        rationale=decision["rationale"],
        investment_thesis=decision["investment_thesis"],
        reason_codes_json=canonical(decision["reason_codes"]),
        supersedes_event_id=decision["supersedes_event_id"],
        idempotency_key=capture.idempotency_key if capture else f"legacy-version-{saved.version}",
        request_sha256=request_hash,
        capture_basis=capture_basis,
        schema_version=SCHEMA,
        method=METHOD,
        evidence_fingerprint=basis.evidence.snapshot_fingerprint,
        snapshot_sha256=snapshot_hash,
        markdown_sha256=sha(rendered),
        snapshot_json=encoded,
        snapshot_markdown=rendered,
        review_json=canonical(saved.model_dump(mode="json")),
    )
    db.add(record)
    db.flush()
    return record


def summary(record):
    return PropertyDecisionSummary(
        **{
            name: getattr(record, name)
            for name in PropertyDecisionSummary.model_fields
            if name != "reason_codes"
        },
        reason_codes=json.loads(record.reason_codes_json),
    )


def history(db, org, property_id, limit, offset):
    property_or_404(db, org, property_id)
    records = (
        db.query(PropertyDecisionEvent)
        .filter_by(
            organization_id=org,
            property_id=property_id,
        )
        .options(
            load_only(
                *(
                    getattr(PropertyDecisionEvent, key)
                    for key in PropertyDecisionSummary.model_fields
                    if key != "reason_codes"
                ),
                PropertyDecisionEvent.reason_codes_json,
            )
        )
        .order_by(PropertyDecisionEvent.review_version.desc())
        .offset(offset)
        .limit(limit + 1)
        .all()
    )
    return PropertyDecisionHistory(
        items=[summary(record) for record in records[:limit]],
        has_more=len(records) > limit,
        limit=limit,
        offset=offset,
        next_offset=offset + limit if len(records) > limit else None,
    )


def event_or_404(db, org, property_id, event_id):
    record = (
        db.query(PropertyDecisionEvent)
        .filter_by(
            organization_id=org,
            property_id=property_id,
            id=event_id,
        )
        .first()
    )
    if record is None:
        raise HTTPException(404, "Property decision not found")
    if (
        sha(record.snapshot_json) != record.snapshot_sha256
        or sha(record.snapshot_markdown) != record.markdown_sha256
    ):
        raise HTTPException(503, "Stored decision integrity check failed")
    return record


def replay_review(record):
    if sha(record.snapshot_json) != record.snapshot_sha256:
        raise HTTPException(503, "Stored decision integrity check failed")
    snapshot = json.loads(record.snapshot_json)
    if canonical(snapshot["review"]) != record.review_json:
        raise HTTPException(503, "Stored decision response integrity check failed")
    return PropertyReviewResponse.model_validate_json(record.review_json)
