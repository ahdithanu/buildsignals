"""One bounded aggregate over stored tenant filings; no external/model calls.

Recency describes the retained inventory, not city completeness, growth or
investment quality. Never substitute collection time for missing filing dates.
"""
from datetime import datetime, timedelta, timezone

from sqlalchemy import and_, case, func, or_
from sqlalchemy.orm import Session

from app.models.ingestion import IngestionSource, PermitRecord
from app.schemas.permit_activity_scores import (
    PermitActivityRegionsResponse,
    PermitActivityScoresResponse,
)
from app.services.map_coverage import STATE_LABELS, UNKNOWN, _filters
from app.services.map_signals import current_record_predicate
from app.utils.org_scope import active_query


def _trimmed(column):
    value = func.coalesce(column, "")
    for whitespace in "\t\n\r\v\f\u00a0":
        value = func.replace(value, whitespace, " ")
    return func.trim(value)


def _non_context_source(db):
    # Arbitrary JSON is permitted in settings. Unknown flag types fail closed,
    # without PostgreSQL's unchecked text-to-Boolean cast or SQLite coercion.
    flag = IngestionSource.settings["context_only"]
    if db.get_bind().dialect.name == "postgresql":
        kind = func.json_typeof(flag)
        false_flag = and_(kind == "boolean", flag.as_string() == "false")
    else:
        kind = func.json_type(IngestionSource.settings, "$.context_only")
        false_flag = kind == "false"
    return or_(kind.is_(None), kind == "null", false_flag)


def _eligible_permits(db):
    return active_query(db.query(PermitRecord), PermitRecord).join(IngestionSource, and_(
        IngestionSource.id == PermitRecord.source_id,
        IngestionSource.organization_id == PermitRecord.organization_id,
    )).filter(current_record_predicate(PermitRecord), IngestionSource.record_type == "permit",
              _non_context_source(db))


def _geography_columns():
    state = func.upper(_trimmed(PermitRecord.state))
    return (case((state.in_(tuple(STATE_LABELS)), state), else_=UNKNOWN),
            func.coalesce(func.nullif(_trimmed(PermitRecord.jurisdiction), ""), UNKNOWN))


def get_permit_activity_regions(db: Session, *, now=None) -> PermitActivityRegionsResponse:
    """Complete state summary, independent of the jurisdiction page or map limits."""
    measured_at = now if now is not None else datetime.now(timezone.utc)
    if measured_at.tzinfo is None:
        raise ValueError("Measurement time must include a timezone")
    geography, jurisdiction = _geography_columns()
    with db.no_autoflush:
        rows = _eligible_permits(db).with_entities(
            geography.label("state"), func.count().label("total"),
            func.count(func.distinct(func.lower(jurisdiction))).label("jurisdictions"),
        ).group_by(geography).order_by(geography).limit(52).all()
    return PermitActivityRegionsResponse(
        measured_at=measured_at.astimezone(timezone.utc),
        total_records=sum(row.total for row in rows),
        total_jurisdictions=sum(row.jurisdictions for row in rows),
        regions=[dict(row._mapping) for row in rows],
    )


def get_permit_activity_scores(
    db: Session, *, state=None, limit=25, offset=0, now=None,
) -> PermitActivityScoresResponse:
    state = _filters(state=state, kind="permit", limit=limit, offset=offset)
    measured_at = now if now is not None else datetime.now(timezone.utc)
    if measured_at.tzinfo is None:
        raise ValueError("Measurement time must include a timezone")
    measured_at = measured_at.astimezone(timezone.utc)
    start = measured_at - timedelta(days=180)
    geography, jurisdiction = _geography_columns()
    key = func.lower(jurisdiction)
    filed = PermitRecord.filed_at
    with db.no_autoflush:
        query = _eligible_permits(db)
        if state is not None:
            query = query.filter(geography == state)
        rows = query.with_entities(
            geography.label("state"), func.min(jurisdiction).label("jurisdiction"),
            func.count().label("total"),
            func.sum(case((filed <= measured_at, 1), else_=0)).label("dated"),
            func.sum(case((and_(filed >= start, filed <= measured_at), 1), else_=0)).label("recent"),
            func.sum(case((filed.is_(None), 1), else_=0)).label("undated"),
            func.sum(case((filed > measured_at, 1), else_=0)).label("future_dated"),
        ).group_by(geography, key).order_by(geography, key).offset(offset).limit(limit + 1).all()
    items = []
    for row in rows[:limit]:
        item = dict(row._mapping)
        known = row.state != UNKNOWN and row.jurisdiction.lower() != UNKNOWN
        item["status"] = "unknown_geography" if not known else "available" if row.dated else "missing_dates"
        item["score"] = round(100 * row.recent / row.dated, 1) if known and row.dated else None
        items.append(item)
    following = offset + limit
    return PermitActivityScoresResponse(
        measured_at=measured_at, window_start=start, state=state, items=items,
        limit=limit, offset=offset,
        next_offset=following if len(rows) > limit and following <= 100000 else None,
        previous_offset=max(0, offset - limit) if offset else None,
    )
