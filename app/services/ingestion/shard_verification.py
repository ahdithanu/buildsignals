"""Read-only bridge from captured SQLite shards to row-level verification.

Legacy count receipts cannot supply missing row lineage. Reports contain fixed
reason codes and counts; provider payloads and property identities stay local.
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import stat
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

from app.services.ingestion.normalization import (
    CANONICAL_FIELDS,
    DATE_FIELDS,
    DECIMAL_FIELDS,
    missing_required_source_fields,
    normalize_permit,
    prepare_mapped_record,
)

MAPPING_KEYS = ("source_field", "canonical_field", "value_semantics", "transform",
                "transform_options", "default_value", "is_required", "is_active")
MAX_DATABASE_BYTES = 256 * 1024 * 1024
SUPPORTED_TRANSFORMS = {
    None, "", "join_fields", "object_path", "arcgis_polygon_centroid", "first_nonempty",
    "value_map", "presence_map", "conditional_map", "unix_milliseconds", "date", "datetime",
    "yyyymm", "multiply", "subtract_fields", "sum_fields", "zero_pad",
}


def _file_hash(path):
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(descriptor, "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_DATABASE_BYTES:
            raise ValueError("DATABASE_SIZE_LIMIT")
        digest, count = hashlib.sha256(), 0
        while chunk := stream.read(min(1024 * 1024, MAX_DATABASE_BYTES + 1 - count)):
            count += len(chunk)
            if count > MAX_DATABASE_BYTES:
                raise ValueError("DATABASE_SIZE_LIMIT")
            digest.update(chunk)
        return digest.hexdigest()


def _json(value):
    return json.loads(value) if isinstance(value, str) else value


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                    allow_nan=False, default=str).encode()).hexdigest()


def _time(value):
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed


def _mapping(row):
    value = {key: row[key] for key in MAPPING_KEYS}
    for key in ("transform_options", "default_value"):
        value[key] = _json(value[key])
    for key in ("is_required", "is_active"):
        if type(value[key]) is not int or value[key] not in (0, 1):
            raise ValueError("MAPPING_BOOLEAN_INVALID")
        value[key] = bool(value[key])
    return value


def _equivalent(field, actual, expected):
    if expected is None or actual is None:
        return actual is expected
    if field in DATE_FIELDS:
        return _time(actual) == expected
    if field in DECIMAL_FIELDS:
        return Decimal(str(actual)) == Decimal(str(expected))
    return actual == expected


def verify_shard(database, receipt, month):
    """Verify one immutable completed shard; no writes, fetches or connections outside SQLite."""
    reasons = set()
    report = {"method": "public-records-shard-verification-v1", "status": "HOLD",
              "row_count": 0, "verified_rows": 0, "reason_codes": [],
              "source_authenticity_verified": False, "source_completeness_verified": False}
    database = Path(database)
    try:
        if database.is_symlink() or any(parent.is_symlink() for parent in database.parents):
            raise ValueError("SYMLINK_PATH")
        if any(Path(str(database) + suffix).exists() for suffix in ("-wal", "-shm", "-journal")):
            raise ValueError("SQLITE_SIDECAR_PRESENT")
        if (receipt.get("checkpoint") is not None or receipt.get("status") != "completed" or
                receipt.get("count_reconciled") is not True or
                any(type(receipt.get(key)) is not int for key in (
                    "provider_count_before", "provider_count_after", "records_seen",
                    "records_inserted", "records_failed"))):
            raise ValueError("RECEIPT_RECONCILIATION_MISMATCH")
        if not database.is_file() or database.stat().st_size > MAX_DATABASE_BYTES:
            raise ValueError("DATABASE_SIZE_LIMIT")
        before = _file_hash(database)
        if receipt.get("database_sha256") != before:
            raise ValueError("DATABASE_HASH_UNPINNED_OR_MISMATCH")
        with sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True) as db:
            db.row_factory = sqlite3.Row
            tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            needed = {"organizations", "ingestion_sources", "source_field_mappings", "ingestion_runs",
                      "raw_source_records", "permit_records"}
            if not needed <= tables:
                raise ValueError("ROW_EVIDENCE_UNAVAILABLE")
            def rows(table):
                limit = 256 if table == "source_field_mappings" else 1000
                values = [dict(row) for row in db.execute(f'SELECT * FROM "{table}" LIMIT ?', (limit + 1,))]
                if len(values) > limit:
                    raise ValueError("ROW_LIMIT_EXCEEDED")
                return values
            sources, organizations = rows("ingestion_sources"), rows("organizations")
            if len(sources) != 1 or len(organizations) != 1:
                raise ValueError("SOURCE_SCOPE_MISMATCH")
            source, organization = sources[0], organizations[0]
            scope = receipt["scope"]
            settings = _json(source["settings"])
            if (source["organization_id"] != organization["id"] or
                    any(source[key] != scope.get(key) for key in
                        ("key", "adapter", "record_type", "jurisdiction", "base_url")) or
                    settings != scope["settings"] or scope != month["scope"]):
                raise ValueError("SOURCE_SCOPE_MISMATCH")
            mappings = rows("source_field_mappings")
            if any(row["source_id"] != source["id"] or row["organization_id"] != organization["id"]
                   for row in mappings):
                raise ValueError("MAPPING_SCOPE_MISMATCH")
            rules = [_mapping(row) for row in mappings]
            if sorted(rules, key=_digest) != sorted(scope["field_mappings"], key=_digest):
                raise ValueError("MAPPING_SCOPE_MISMATCH")
            # Replay the same source-scoped relationship query used by ingestion.
            # SQLite may choose its source/canonical index; a full-table scan has
            # a different order and changes generated __mapped_<index> keys.
            scoped_rules = [_mapping(dict(row)) for row in db.execute(
                "SELECT * FROM source_field_mappings WHERE source_id=?", (source["id"],))]
            if any(rule["is_active"] and rule["transform"] not in SUPPORTED_TRANSFORMS for rule in scoped_rules):
                raise ValueError("UNSUPPORTED_TRANSFORM")
            active = [SimpleNamespace(**rule) for rule in scoped_rules if rule["is_active"]]
            defaults = {**settings.get("defaults", {}),
                        **({"jurisdiction": source["jurisdiction"]} if source["jurisdiction"] else {})}
            runs, raw, canonical = rows("ingestion_runs"), rows("raw_source_records"), rows("permit_records")
            report["row_count"] = len(raw)
            if len(runs) != 1 or runs[0]["id"] != receipt["run_id"]:
                raise ValueError("RUN_LINEAGE_MISMATCH")
            run = runs[0]
            if (run["status"] != "completed" or _json(run["checkpoint"]) is not None or
                    any(type(run[key]) is not int or run[key] != receipt["provider_count_before"]
                        for key in ("records_seen", "records_inserted")) or
                    run["records_failed"] != 0 or run["records_updated"] != 0):
                reasons.add("RUN_RECONCILIATION_MISMATCH")
            for row in [run, *raw, *canonical]:
                if row["organization_id"] != organization["id"] or row["source_id"] != source["id"]:
                    reasons.add("ROW_SCOPE_MISMATCH")
            raw_by_id = {row["id"]: row for row in raw}
            if len(raw_by_id) != len(raw) or len(canonical) != len(raw):
                reasons.add("ROW_JOIN_MISMATCH")
            linked = [row["latest_raw_record_id"] for row in canonical]
            if len(set(linked)) != len(linked) or set(linked) != set(raw_by_id):
                reasons.add("ROW_JOIN_MISMATCH")
            normalization_hash = _digest({"record_type": source["record_type"],
                "jurisdiction": source["jurisdiction"], "defaults": settings.get("defaults", {}),
                "mappings": sorted([{k: v for k, v in rule.items() if k != "is_active"}
                                    for rule in rules if rule["is_active"]],
                                   key=lambda row: (row["source_field"], row["canonical_field"]))})
            batch_sources, batch_outputs = [], []
            from app.services.ingestion.batch_verification import (
                json_safe,
                source_content_hash,
                verify_batch,
            )
            for item in raw:
                payload = _json(item["payload"])
                batch_sources.append({"locator": item["id"], "payload": payload,
                                      "content_sha256": source_content_hash(payload)})
            for row in canonical:
                item = raw_by_id.get(row["latest_raw_record_id"])
                if item is None:
                    continue
                payload = _json(item["payload"])
                try:
                    if missing_required_source_fields(payload, active):
                        raise ValueError("REQUIRED_SOURCE_FIELD_MISSING")
                    prepared, fields = prepare_mapped_record(payload, active, as_of=_time(receipt["started_at"]))
                    normalized = normalize_permit(prepared, fields, defaults=defaults)
                    if (item["run_id"] != run["id"] or item["record_type"] != "permit" or
                            item["external_record_id"] != normalized.source_record_id or
                            row["external_record_id"] != normalized.source_record_id):
                        raise ValueError("ROW_IDENTITY_MISMATCH")
                    if item["content_hash"] != normalized.fingerprint:
                        raise ValueError("PREPARED_CONTENT_HASH_MISMATCH")
                    if (type(row["is_active"]) is not int or row["is_active"] != 1 or
                            row["retired_at"] is not None or
                            any(_time(row[field]) != _time(item["received_at"])
                                for field in ("first_seen_at", "last_seen_at"))):
                        raise ValueError("CANONICAL_STATE_MISMATCH")
                    if row["normalization_hash"] != normalization_hash:
                        raise ValueError("NORMALIZATION_SCOPE_MISMATCH")
                    for field in CANONICAL_FIELDS - {"source_record_id"}:
                        if not _equivalent(field, row[field], normalized.values.get(field)):
                            raise ValueError("CANONICAL_VALUES_MISMATCH")
                    persisted = {field: row[field] for field in normalized.values
                                 if field != "source_record_id"}
                    for field in set(persisted) & DATE_FIELDS:
                        if persisted[field] is not None:
                            persisted[field] = _time(persisted[field])
                    for field in set(persisted) & DECIMAL_FIELDS:
                        if persisted[field] is not None:
                            actual = Decimal(str(persisted[field]))
                            expected = Decimal(str(normalized.values[field]))
                            # SQLite NUMERIC drops insignificant zeroes. Restore
                            # representation only after exact value equality;
                            # storage rounding remains a verification failure.
                            if actual != expected:
                                raise ValueError("CANONICAL_VALUES_MISMATCH")
                            persisted[field] = actual.quantize(expected)
                    persisted["source_record_id"] = row["external_record_id"]
                    batch_outputs.append({"source_locator": item["id"],
                        "external_record_id": row["external_record_id"],
                        "source_content_sha256": source_content_hash(payload),
                        "values": json_safe(persisted)})
                    report["verified_rows"] += 1
                except (ValueError, TypeError, KeyError, AttributeError, ArithmeticError, RecursionError) as exc:
                    if str(exc) in {"REQUIRED_SOURCE_FIELD_MISSING", "ROW_IDENTITY_MISMATCH",
                                    "PREPARED_CONTENT_HASH_MISMATCH", "NORMALIZATION_SCOPE_MISMATCH",
                                    "CANONICAL_VALUES_MISMATCH", "CANONICAL_STATE_MISMATCH"}:
                        reasons.add(str(exc))
                    reasons.add("ROW_NORMALIZATION_MISMATCH")
            if len(raw) != receipt["provider_count_before"]:
                reasons.add("ROW_COUNT_MISMATCH")
            batch = verify_batch({"schema_version": 1,
                "manifest": {"source_key": source["key"], "org_id": organization["id"],
                    "record_type": source["record_type"], "source_url": source["base_url"],
                    "scope": settings["connector"]["where"], "captured_at": receipt["started_at"],
                    "source_count_before": receipt["provider_count_before"],
                    "source_count_after": receipt["provider_count_after"],
                    "pagination_complete": receipt["checkpoint"] is None},
                "field_mappings": {}, "defaults": defaults, "required_fields": [],
                "mapping_rules": scoped_rules, "source_records": batch_sources,
                "output_records": batch_outputs})
            # Keep the public audit aggregate-only; row identities and values are not receipts.
            report["batch_verification"] = {key: batch[key] for key in
                                            ("status", "reasons", "counts", "verifier_version",
                                             "normalization_config_sha256", "manifest_sha256")}
            if batch["status"] != "PASS":
                reasons.add("BATCH_VERIFICATION_HOLD")
        if _file_hash(database) != before:
            reasons.add("DATABASE_CHANGED_DURING_VERIFICATION")
    except (sqlite3.Error, ValueError, KeyError, TypeError, AttributeError, OSError,
            ArithmeticError, RecursionError) as exc:
        if str(exc) in {"SYMLINK_PATH", "ROW_EVIDENCE_UNAVAILABLE", "SOURCE_SCOPE_MISMATCH",
                        "MAPPING_SCOPE_MISMATCH", "MAPPING_BOOLEAN_INVALID", "RUN_LINEAGE_MISMATCH",
                        "SQLITE_SIDECAR_PRESENT", "RECEIPT_RECONCILIATION_MISMATCH",
                        "DATABASE_SIZE_LIMIT", "DATABASE_HASH_UNPINNED_OR_MISMATCH", "ROW_LIMIT_EXCEEDED",
                        "UNSUPPORTED_TRANSFORM"}:
            reasons.add(str(exc))
        reasons.add("ROW_EVIDENCE_UNAVAILABLE")
    report["reason_codes"] = sorted(reasons)
    report["status"] = "PASS" if not reasons else "HOLD"
    return report
