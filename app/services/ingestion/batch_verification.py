"""Pure closed-world reconciliation. Caller declarations never establish authenticity."""

from __future__ import annotations

import json
import math
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from pydantic import ValidationError

from app.schemas.ingestion_verification import (
    OutputRecord,
    SourceRecord,
    VerificationBatch,
    VerificationManifest,
)
from app.services.ingestion.normalization import (
    CANONICAL_FIELDS,
    PARCEL_CANONICAL_FIELDS,
    PLANNING_CANONICAL_FIELDS,
    missing_required_source_fields,
    normalize_parcel,
    normalize_permit,
    normalize_planning_record,
    prepare_mapped_record,
    record_fingerprint,
)

VERIFIER_VERSION = "public-records-batch-v1"


def _json_input(value, depth=0):
    if depth > 24:
        raise ValueError("depth")
    if value is None or type(value) in (str, bool, int):
        return
    if type(value) is float and math.isfinite(value):
        return
    if type(value) is list:
        for item in value:
            _json_input(item, depth + 1)
        return
    if type(value) is dict and all(type(key) is str for key in value):
        for item in value.values():
            _json_input(item, depth + 1)
        return
    raise ValueError("non JSON value")


def source_content_hash(payload: dict) -> str:
    """Hash canonical JSON payload, not downloaded response bytes."""
    _json_input(payload)
    return record_fingerprint(payload)


def json_safe(value: Any) -> Any:
    if isinstance(value, datetime):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("naive normalized date")
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError("nonfinite decimal")
        return str(value)
    if isinstance(value, dict):
        return {key: json_safe(item) for key, item in value.items()}
    if isinstance(value, list):
        return [json_safe(item) for item in value]
    _json_input(value)
    return value


def verify_batch(value: dict) -> dict:
    report = {
        "schema_version": 1,
        "verifier_version": VERIFIER_VERSION,
        "normalization_config_sha256": None,
        "manifest_sha256": None,
        "passed": False,
        "status": "HOLD",
        "reasons": [],
        "counts": dict.fromkeys(
            ("observed", "accepted", "candidate", "rejected", "duplicate", "filtered"), 0
        ),
        "rows": [],
        "output_rows": [],
        "accepted_records": [],
        "source_authenticity_verified": False,
        "source_completeness_verified": False,
    }
    reasons = set()
    try:
        _json_input(value)
        if len(json.dumps(value, allow_nan=False)) > 16_000_000:
            raise ValueError("size")
        batch = VerificationBatch.model_validate(value)
    except (ValidationError, ValueError, TypeError, OverflowError, RecursionError):
        report["reasons"] = ["INVALID_BATCH_SCHEMA"]
        return report
    manifest = batch.manifest
    report["manifest_sha256"] = source_content_hash(value["manifest"])
    report["normalization_config_sha256"] = source_content_hash(
        {
            "record_type": manifest.record_type,
            "field_mappings": batch.field_mappings,
            "mapping_rules": [rule.model_dump() for rule in batch.mapping_rules],
            "defaults": batch.defaults,
            "required_fields": batch.required_fields,
        }
    )
    if any(rule.is_active and rule.transform == "regex_extract" for rule in batch.mapping_rules):
        reasons.add("UNSUPPORTED_TRANSFORM")
    observed = len(batch.source_records)
    report["counts"]["observed"] = observed
    if manifest.source_count_before is None or manifest.source_count_after is None:
        reasons.add("MISSING_SOURCE_COUNTS")
    elif manifest.source_count_before != manifest.source_count_after:
        reasons.add("SOURCE_COUNT_CHANGED")
    elif manifest.source_count_after != observed:
        reasons.add("SOURCE_COUNT_MISMATCH")
    if not manifest.pagination_complete:
        reasons.add("PAGINATION_INCOMPLETE")
    fields, normalizer = {
        "permit": (CANONICAL_FIELDS, normalize_permit),
        "parcel": (PARCEL_CANONICAL_FIELDS, normalize_parcel),
        "planning": (PLANNING_CANONICAL_FIELDS, normalize_planning_record),
    }[manifest.record_type]
    mapping_targets = list(batch.field_mappings.values()) + [
        rule.canonical_field for rule in batch.mapping_rules if rule.is_active
    ]
    if (
        "source_record_id" in batch.defaults
        or "source_record_id" not in mapping_targets
        or any(
            rule.canonical_field == "source_record_id" and rule.default_value
            for rule in batch.mapping_rules
        )
        or (set(mapping_targets) | set(batch.defaults) | set(batch.required_fields)) - fields
        or len(mapping_targets) != len(set(mapping_targets))
    ):
        reasons.add("INVALID_MAPPING")
    canonical, ids, locators = {}, {}, set()
    for index, raw in enumerate(batch.source_records):
        row = {
            "index": index,
            "locator": None,
            "fate": "rejected",
            "reason_codes": [],
            "canonical_locator": None,
            "content_sha256": None,
            "external_record_id": None,
            "source_url": manifest.source_url,
        }
        report["rows"].append(row)
        try:
            source = SourceRecord.model_validate(raw)
            row["locator"] = source.locator
            row["content_sha256"] = digest = source_content_hash(source.payload)
            if source.locator in locators:
                raise ValueError("DUPLICATE_SOURCE_LOCATOR")
            locators.add(source.locator)
            if digest != source.content_sha256:
                raise ValueError("SOURCE_HASH_MISMATCH")
            if "UNSUPPORTED_TRANSFORM" in reasons:
                raise ValueError("UNSUPPORTED_TRANSFORM")
            if "INVALID_MAPPING" in reasons:
                raise ValueError("INVALID_MAPPING")
            if missing_required_source_fields(source.payload, batch.mapping_rules):
                raise ValueError("MISSING_REQUIRED_SOURCE_FIELD")
            prepared, mapping = (
                prepare_mapped_record(
                    source.payload, batch.mapping_rules, as_of=manifest.captured_at
                )
                if batch.mapping_rules
                else (source.payload, batch.field_mappings)
            )
            identity_fields = [
                key for key, target in mapping.items() if target == "source_record_id"
            ]
            if len(identity_fields) != 1 or type(prepared.get(identity_fields[0])) not in (
                str,
                int,
            ):
                raise ValueError("INVALID_SOURCE_IDENTIFIER")
            normalized = normalizer(prepared, mapping, defaults=batch.defaults)
            values = json_safe(normalized.values)
            if values.get("source_url") is not None:
                try:
                    if type(values["source_url"]) is not str or len(values["source_url"]) > 2000:
                        raise ValueError("Invalid URL")
                    VerificationManifest.safe_url(values["source_url"])
                except (ValueError, TypeError):
                    raise ValueError("UNSAFE_RECORD_URL") from None
            if any(
                values.get(field) is None or values.get(field) == ""
                for field in batch.required_fields
            ):
                raise ValueError("MISSING_REQUIRED_FIELD")
            row["external_record_id"] = external_id = normalized.source_record_id
            expected = {
                "source_locator": source.locator,
                "external_record_id": external_id,
                "source_content_sha256": digest,
                "values": values,
            }
            if external_id in ids:
                previous = canonical[ids[external_id]]
                if previous["source_content_sha256"] != digest or previous["values"] != values:
                    raise ValueError("CONFLICTING_EXTERNAL_ID")
                row.update(fate="duplicate", canonical_locator=ids[external_id])
            else:
                ids[external_id] = source.locator
                canonical[source.locator] = expected
                row["fate"] = "candidate"
        except ValidationError:
            row["reason_codes"] = ["INVALID_SOURCE_SCHEMA"]
        except (ValueError, TypeError, ArithmeticError, KeyError, AttributeError) as exc:
            code = str(exc)
            known = {
                "DUPLICATE_SOURCE_LOCATOR",
                "SOURCE_HASH_MISMATCH",
                "INVALID_MAPPING",
                "MISSING_REQUIRED_SOURCE_FIELD",
                "MISSING_REQUIRED_FIELD",
                "CONFLICTING_EXTERNAL_ID",
                "UNSUPPORTED_TRANSFORM",
                "UNSAFE_RECORD_URL",
                "INVALID_SOURCE_IDENTIFIER",
            }
            row["reason_codes"] = [code if code in known else "NORMALIZATION_FAILED"]
        if row["reason_codes"]:
            reasons.update(row["reason_codes"])
    seen = set()
    for output_index, raw in enumerate(batch.output_records):
        output_row = {"index": output_index, "source_locator": None, "reason_codes": []}
        report["output_rows"].append(output_row)
        try:
            output = OutputRecord.model_validate(raw)
            locator = output.source_locator
            output_row["source_locator"] = locator
            if locator in seen:
                output_row["reason_codes"].append("DUPLICATE_OUTPUT")
            seen.add(locator)
            expected = canonical.get(locator)
            if expected is None:
                output_row["reason_codes"].append("EXTRA_OUTPUT")
            elif json.dumps(output.model_dump(), sort_keys=True) != json.dumps(
                expected, sort_keys=True
            ):
                output_row["reason_codes"].append("OUTPUT_MISMATCH")
        except ValidationError:
            output_row["reason_codes"].append("INVALID_OUTPUT_SCHEMA")
        reasons.update(output_row["reason_codes"])
    missing_outputs = set(canonical) - seen
    if missing_outputs:
        reasons.add("MISSING_OUTPUT")
        for row in report["rows"]:
            if row["locator"] in missing_outputs and row["fate"] == "candidate":
                row["reason_codes"].append("MISSING_OUTPUT")
    if not reasons:
        report.update(passed=True, status="PASS", accepted_records=list(canonical.values()))
        for row in report["rows"]:
            if row["fate"] == "candidate":
                row["fate"] = "accepted"
    for row in report["rows"]:
        report["counts"][row["fate"]] += 1
    report["reasons"] = sorted(reasons)
    return report
