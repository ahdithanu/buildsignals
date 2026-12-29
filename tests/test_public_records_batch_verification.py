"""Closed-world batch reconciliation with entirely synthetic public records."""

from copy import deepcopy

import pytest

from app.services.ingestion.batch_verification import source_content_hash, verify_batch


def fixture():
    payload = {"id": "p1", "address": "1 Example St", "units": "4"}
    digest = source_content_hash(payload)
    return {
        "schema_version": 1,
        "manifest": {
            "source_key": "synthetic",
            "org_id": "o1",
            "record_type": "permit",
            "source_url": "https://example.com/records",
            "scope": "synthetic one-page fixture",
            "captured_at": "2026-01-01T00:00:00Z",
            "source_count_before": 1,
            "source_count_after": 1,
            "pagination_complete": True,
        },
        "field_mappings": {"id": "source_record_id", "address": "address", "units": "units"},
        "source_records": [{"locator": "row1", "payload": payload, "content_sha256": digest}],
        "output_records": [
            {
                "source_locator": "row1",
                "external_record_id": "p1",
                "source_content_sha256": digest,
                "values": {"source_record_id": "p1", "address": "1 Example St", "units": 4},
            }
        ],
    }


def test_success_and_no_mutation():
    batch = fixture()
    original = deepcopy(batch)
    result = verify_batch(batch)
    assert result["passed"] and result["counts"]["accepted"] == 1
    assert result["source_authenticity_verified"] is False
    assert result["source_completeness_verified"] is False
    assert batch == original


@pytest.mark.parametrize(
    "change,reason",
    [
        (lambda b: b["manifest"].pop("source_count_before"), "MISSING_SOURCE_COUNTS"),
        (lambda b: b["manifest"].update(source_count_after=2), "SOURCE_COUNT_CHANGED"),
        (lambda b: b["manifest"].update(pagination_complete=False), "PAGINATION_INCOMPLETE"),
        (lambda b: b["source_records"][0].update(content_sha256="0" * 64), "SOURCE_HASH_MISMATCH"),
        (lambda b: b["output_records"].clear(), "MISSING_OUTPUT"),
        (
            lambda b: b["output_records"].append(deepcopy(b["output_records"][0])),
            "DUPLICATE_OUTPUT",
        ),
        (lambda b: b["output_records"][0]["values"].update(units=5), "OUTPUT_MISMATCH"),
        (
            lambda b: b["output_records"][0].update(source_content_sha256="0" * 64),
            "OUTPUT_MISMATCH",
        ),
        (lambda b: b["manifest"].update(source_count_before=True), "INVALID_BATCH_SCHEMA"),
        (lambda b: b["manifest"].update(captured_at="2026-01-01T00:00:00"), "INVALID_BATCH_SCHEMA"),
        (lambda b: b["manifest"].update(source_url="file:///tmp/private"), "INVALID_BATCH_SCHEMA"),
        (lambda b: b.update(source_authenticity_verified=True), "INVALID_BATCH_SCHEMA"),
        (
            lambda b: b["source_records"][0]["payload"].update(units=float("nan")),
            "INVALID_BATCH_SCHEMA",
        ),
    ],
)
def test_fail_closed(change, reason):
    batch = fixture()
    change(batch)
    result = verify_batch(batch)
    assert result["status"] == "HOLD"
    assert reason in result["reasons"]
    assert result["accepted_records"] == [] and result["counts"]["accepted"] == 0


def test_duplicate_and_conflicting_id():
    batch = fixture()
    second = deepcopy(batch["source_records"][0])
    second["locator"] = "row2"
    batch["source_records"].append(second)
    batch["manifest"].update(source_count_before=2, source_count_after=2)
    result = verify_batch(batch)
    assert result["passed"]
    assert result["rows"][1]["fate"] == "duplicate"
    assert result["rows"][1]["canonical_locator"] == "row1"
    second["payload"]["units"] = "8"
    second["content_sha256"] = source_content_hash(second["payload"])
    result = verify_batch(batch)
    assert "CONFLICTING_EXTERNAL_ID" in result["reasons"]
    assert result["accepted_records"] == []


def test_rejected_row_has_fixed_reason_no_payload_echo():
    batch = fixture()
    batch["source_records"][0]["payload"]["id"] = ""
    batch["source_records"][0]["content_sha256"] = source_content_hash(
        batch["source_records"][0]["payload"]
    )
    result = verify_batch(batch)
    assert result["rows"][0]["reason_codes"] == ["NORMALIZATION_FAILED"]
    assert "payload" not in result["rows"][0]


def test_deterministic_mapping_rule_at_capture_time():
    batch = fixture()
    batch.pop("field_mappings")
    batch["mapping_rules"] = [
        {"source_field": "id", "canonical_field": "source_record_id"},
        {"source_field": "address", "canonical_field": "address"},
        {
            "source_field": "units",
            "canonical_field": "units",
            "transform": "multiply",
            "transform_options": {"factor": 2},
        },
    ]
    batch["output_records"][0]["values"]["units"] = 8
    assert verify_batch(batch)["passed"]
    assert verify_batch(batch) == verify_batch(batch)


@pytest.mark.parametrize("record_type", ["parcel", "planning"])
def test_other_existing_normalizers(record_type):
    batch = fixture()
    batch["manifest"]["record_type"] = record_type
    del batch["field_mappings"]["units"]
    del batch["output_records"][0]["values"]["units"]
    if record_type == "planning":
        batch["defaults"] = {"title": "Synthetic hearing"}
        batch["output_records"][0]["values"].update(
            title="Synthetic hearing", event_type="planning_item", confidence=1.0
        )
    assert verify_batch(batch)["passed"]


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost/records",
        "https://127.0.0.1/r",
        "https://10.0.0.1/r",
        "https://example.com:wrong/r",
        "https://user:password@example.com/r",
    ],
)
def test_non_public_or_malformed_source_url(url):
    batch = fixture()
    batch["manifest"]["source_url"] = url
    assert verify_batch(batch)["reasons"] == ["INVALID_BATCH_SCHEMA"]


def test_default_cannot_manufacture_identifier():
    batch = fixture()
    del batch["field_mappings"]["id"]
    batch["defaults"] = {"source_record_id": "p1"}
    result = verify_batch(batch)
    assert "INVALID_MAPPING" in result["reasons"]
    assert result["accepted_records"] == []


def test_output_rejection_has_own_locator_reason():
    batch = fixture()
    batch["output_records"][0]["values"]["units"] = True
    result = verify_batch(batch)
    assert result["output_rows"] == [
        {"index": 0, "source_locator": "row1", "reason_codes": ["OUTPUT_MISMATCH"]}
    ]
    assert result["counts"]["candidate"] == 1
    assert (
        sum(
            result["counts"][key]
            for key in ("accepted", "candidate", "rejected", "duplicate", "filtered")
        )
        == result["counts"]["observed"]
    )


def test_regex_refused_before_mapping_execution(monkeypatch):
    import app.services.ingestion.batch_verification as verifier

    batch = fixture()
    batch.pop("field_mappings")
    batch["mapping_rules"] = [
        {"source_field": "id", "canonical_field": "source_record_id"},
        {
            "source_field": "address",
            "canonical_field": "address",
            "transform": "regex_extract",
            "transform_options": {"pattern": "(a+)+$"},
        },
    ]

    def forbidden(*args, **kwargs):
        raise AssertionError("UNSAFE_TRANSFORM_EXECUTED")

    monkeypatch.setattr(verifier, "prepare_mapped_record", forbidden)
    result = verifier.verify_batch(batch)
    assert "UNSUPPORTED_TRANSFORM" in result["reasons"]
    assert result["rows"][0]["reason_codes"] == ["UNSUPPORTED_TRANSFORM"]
    assert result["accepted_records"] == []


@pytest.mark.parametrize(
    "url",
    [
        "javascript:alert(1)",
        "http://127.0.0.1/private",
        "https://user:password@example.com/",
        "file:///tmp/private",
    ],
)
def test_unsafe_normalized_link_refused(url):
    batch = fixture()
    batch["defaults"] = {"source_url": url}
    batch["output_records"][0]["values"]["source_url"] = url
    result = verify_batch(batch)
    assert "UNSAFE_RECORD_URL" in result["reasons"]
    assert result["rows"][0]["reason_codes"] == ["UNSAFE_RECORD_URL"]
    assert result["accepted_records"] == []


def test_normalization_config_identity_is_stable_and_sensitive_to_policy():
    batch = fixture()
    first = verify_batch(batch)
    assert first["verifier_version"] == "public-records-batch-v1"
    assert len(first["normalization_config_sha256"]) == 64
    assert (
        first["normalization_config_sha256"]
        == verify_batch(deepcopy(batch))["normalization_config_sha256"]
    )
    batch["required_fields"] = ["address"]
    assert (
        first["normalization_config_sha256"] != verify_batch(batch)["normalization_config_sha256"]
    )


@pytest.mark.parametrize("identity", [True, False, 1.5, ["p1"], {"id": "p1"}])
@pytest.mark.parametrize("use_rules", [False, True])
def test_typed_source_identifier_is_not_coerced_from_ambiguous_types(identity, use_rules):
    batch = fixture()
    source = batch["source_records"][0]
    source["payload"]["id"] = identity
    source["content_sha256"] = source_content_hash(source["payload"])
    if use_rules:
        batch["mapping_rules"] = [
            {"source_field": source, "canonical_field": target}
            for source, target in batch.pop("field_mappings").items()
        ]
    result = verify_batch(batch)
    assert "INVALID_SOURCE_IDENTIFIER" in result["reasons"]
    assert result["rows"][0]["reason_codes"] == ["INVALID_SOURCE_IDENTIFIER"]
    assert result["accepted_records"] == []


@pytest.mark.parametrize("identity", [0, 123, "True", " p1 "])
def test_real_integer_and_string_identifiers_remain_supported(identity):
    batch = fixture()
    source = batch["source_records"][0]
    source["payload"]["id"] = identity
    source["content_sha256"] = source_content_hash(source["payload"])
    output = batch["output_records"][0]
    output["external_record_id"] = str(identity).strip()
    output["values"]["source_record_id"] = str(identity).strip()
    output["source_content_sha256"] = source["content_sha256"]
    assert verify_batch(batch)["passed"]


@pytest.mark.parametrize(
    "field,new_value",
    [
        ("org_id", "other-org"),
        ("source_key", "other-source"),
        ("scope", "other-scope"),
        ("captured_at", "2026-01-02T00:00:00Z"),
    ],
)
def test_receipt_binds_complete_manifest(field, new_value):
    batch = fixture()
    before = verify_batch(batch)
    batch["manifest"][field] = new_value
    after = verify_batch(batch)
    assert before["passed"] and after["passed"]
    assert before["manifest_sha256"] != after["manifest_sha256"]
    assert after["manifest_sha256"] == source_content_hash(batch["manifest"])
