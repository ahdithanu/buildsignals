"""Bounded evidence projection from one read snapshot; no fact promotion."""

import hashlib
import json
from contextlib import contextmanager
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session

from app.models.organization import Organization
from app.models.property_buy_box import PropertyBuyBox
from app.models.property_evidence import PropertyEvidenceClaim
from app.models.property_intake import PropertyIntakeRecord
from app.schemas.property_buy_box import PropertyBuyBoxResponse
from app.schemas.property_evidence import (
    FACT_LABELS,
    EvidenceClaimCreate,
    EvidenceClaimResponse,
    EvidenceCoverage,
    EvidenceCoverageItem,
    EvidenceFact,
    EvidenceSummary,
    EvidenceValueGroup,
    PropertyEvidenceView,
)
from app.schemas.property_intake import IntakePropertyResponse
from app.services.property_buy_box import evaluate

MAX_CLAIMS = 200
RECHECK_DAYS = 90


def fingerprint(value):
    return hashlib.sha256(
        json.dumps(
            value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str
        ).encode()
    ).hexdigest()


def content_digest(payload: EvidenceClaimCreate):
    return fingerprint(
        {"method": "property-evidence-claim-v1", "claim": payload.model_dump(mode="json")}
    )


def warnings_for(reference, checked, match, today, *, imported=False):
    result = []
    if not reference:
        result.append("missing_reference")
    if checked is None:
        result.append("missing_checked_date")
    elif (today - checked).days > RECHECK_DAYS:
        result.append("recheck_due")
    if match == "unconfirmed":
        result.append("unconfirmed_match")
    if imported:
        result.append("imported_row_source_association")
    return result


def claim_response(record, today=None):
    today = today or datetime.now(timezone.utc).date()
    fields = {
        name: getattr(record, name)
        for name in (
            "id",
            "fact_key",
            "value",
            "source_name",
            "source_reference",
            "checked_date",
            "as_of_date",
            "note",
            "property_match",
            "created_at",
            "created_by",
            "withdrawn_at",
            "withdrawn_by",
            "withdrawal_reason",
        )
    }
    return EvidenceClaimResponse(
        origin="manual",
        **fields,
        warnings=warnings_for(
            record.source_reference, record.checked_date, record.property_match, today
        ),
    )


IDENTITY_SQL = "SELECT current_user, session_user, current_database(), current_setting('search_path'), current_schemas(true)"


@contextmanager
def evidence_read_session(db: Session, organization_id: str):
    """Consume an auth-only read transaction, then open a bounded snapshot.

    Core-DML callers are unsupported. Pending ORM changes are refused without
    flushing or rolling them back. Release the authentication checkout before
    requesting another connection so single-slot pools remain usable.
    """
    if db.new or db.dirty or db.deleted:
        raise HTTPException(
            503, "Evidence snapshots require an authentication-only read transaction"
        )
    engine = db.get_bind()
    if isinstance(engine, Connection):
        raise HTTPException(
            503,
            "Evidence snapshots require an engine-bound session; connection overrides are not discarded",
        )
    auth_identity = None
    if engine.dialect.name == "postgresql":
        auth_identity = tuple(db.connection().exec_driver_sql(IDENTITY_SQL).one())
    db.rollback()
    with engine.connect() as connection:
        try:
            dialect = connection.dialect.name
            if dialect == "postgresql":
                connection = connection.execution_options(
                    isolation_level="REPEATABLE READ", postgresql_readonly=True
                )
                connection.begin()
                read_identity = tuple(connection.exec_driver_sql(IDENTITY_SQL).one())
                if read_identity != auth_identity:
                    raise HTTPException(
                        503,
                        "Evidence snapshot connection security context does not match authentication",
                    )
                connection.execute(
                    text("SELECT set_config('app.current_org', :org, true)"),
                    {"org": organization_id},
                )
                connection.exec_driver_sql("SET LOCAL statement_timeout = '10s'")
                connection.exec_driver_sql("SET LOCAL lock_timeout = '2s'")
                contract = "postgresql_repeatable_read_read_only"
            elif dialect == "sqlite":
                connection.exec_driver_sql("BEGIN")
                contract = "sqlite_snapshot_read"
            else:
                raise HTTPException(503, "Evidence snapshots are unavailable for this database")
            with Session(bind=connection, autoflush=False, expire_on_commit=False) as read:
                yield read, contract
        finally:
            connection.rollback()


def lock_research_workspace(db, organization_id, *, exclusive=False):
    """One lock order for criteria, claims, decisions and confirmed tenant erase."""
    if db.get_bind().dialect.name == "sqlite":
        # SQLite ignores row locks. Reserve its write transaction before reading
        # mutable decision inputs; do not change any organization values.
        db.execute(text("UPDATE organizations SET id=id WHERE id=:org"), {"org": organization_id})
    organization = (
        db.query(Organization)
        .filter_by(id=organization_id)
        .with_for_update(read=not exclusive)
        .first()
    )
    if organization is None:
        raise HTTPException(404, "Workspace not found")
    return organization


def property_or_404(db, organization_id, property_id, *, lock=False):
    if lock:
        lock_research_workspace(db, organization_id)
    query = db.query(PropertyIntakeRecord).filter_by(
        organization_id=organization_id, id=property_id
    )
    if lock:
        query = query.with_for_update()
    record = query.first()
    if record is None:
        raise HTTPException(404, "Property not found")
    return record


def view(db: Session, organization_id: str, property_id: str, read_contract: str):
    today = datetime.now(timezone.utc).date()
    record = property_or_404(db, organization_id, property_id)
    stored = (
        db.query(PropertyEvidenceClaim)
        .filter_by(organization_id=organization_id, property_id=property_id)
        .order_by(PropertyEvidenceClaim.created_at, PropertyEvidenceClaim.id)
        .limit(MAX_CLAIMS + 1)
        .all()
    )
    complete = len(stored) <= MAX_CLAIMS
    stored = stored[:MAX_CLAIMS]
    claims = []
    for key in FACT_LABELS:
        value = getattr(record, key)
        if value is None or (isinstance(value, str) and not value.strip()):
            continue
        claims.append(
            EvidenceClaimResponse(
                id=f"import:{record.id}:{key}",
                origin="csv_import",
                fact_key=key,
                value=value,
                source_name=record.source_name,
                source_reference=record.source_reference,
                checked_date=record.checked_date,
                as_of_date=None,
                note="Imported CSV row source association; not field-level verification.",
                property_match="unconfirmed",
                created_at=record.created_at,
                created_by=record.author_id,
                warnings=warnings_for(
                    record.source_reference,
                    record.checked_date,
                    "unconfirmed",
                    today,
                    imported=True,
                ),
            )
        )
    claims.extend(claim_response(item, today) for item in stored)
    active = [item for item in claims if item.withdrawn_at is None]
    facts = []
    for key, label in FACT_LABELS.items():
        relevant = [item for item in active if item.fact_key == key]
        grouped = {}
        for item in relevant:
            normalized = (
                " ".join(item.value.split()).casefold()
                if isinstance(item.value, str)
                else item.value
            )
            identity = fingerprint([type(item.value).__name__, normalized])
            grouped.setdefault(
                identity, EvidenceValueGroup(value=item.value, claim_ids=[])
            ).claim_ids.append(item.id)
        status = (
            "conflict"
            if len(grouped) > 1
            else "incomplete"
            if not complete
            else "recorded"
            if grouped
            else "missing"
        )
        warnings = sorted({warning for item in relevant for warning in item.warnings})
        if len(grouped) > 1:
            warnings.append("apparent_difference_check_as_of_and_property_match")
        if not complete:
            warnings.append("evidence_truncated")
        facts.append(
            EvidenceFact(
                fact_key=key,
                label=label,
                status=status,
                values=list(grouped.values()),
                warnings=warnings,
            )
        )
    box = db.query(PropertyBuyBox).filter_by(organization_id=organization_id).first()
    result = PropertyEvidenceView(
        property=IntakePropertyResponse.model_validate(record),
        buy_box=PropertyBuyBoxResponse.model_validate(box) if box else None,
        recorded_fit=evaluate(record, box),
        facts=facts,
        claims=claims,
        summary=EvidenceSummary(
            missing_fact_keys=[item.fact_key for item in facts if item.status == "missing"],
            conflicting_fact_keys=[item.fact_key for item in facts if item.status == "conflict"],
            unconfirmed_fact_keys=[item.fact_key for item in facts if item.values],
            recheck_due_claim_ids=[item.id for item in active if "recheck_due" in item.warnings],
            active_claim_count=len(active),
            withdrawn_claim_count=len(claims) - len(active),
        ),
        coverage=EvidenceCoverage(
            development=EvidenceCoverageItem(
                explanation="No qualified permit/project linkage is connected in this view; missing linkage is not proof of no activity."
            ),
            financing=EvidenceCoverageItem(
                explanation="No qualified loan-history linkage is connected in this view; multiple loans require separately scoped evidence."
            ),
        ),
        coverage_complete=complete,
        as_of_date=today,
        read_contract=read_contract,
        snapshot_fingerprint="pending",
    )
    result.snapshot_fingerprint = fingerprint(
        {
            "organization_id": organization_id,
            "view": result.model_dump(mode="json", exclude={"snapshot_fingerprint"}),
        }
    )
    return result
