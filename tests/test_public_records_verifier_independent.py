"""Independent adversarial public-records verification tests; synthetic local data only."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from scripts.verify_public_records_batch import read_batch, write_report


def test_independent_input_rejects_duplicate_keys_and_nonfinite_json(tmp_path):
    source = tmp_path / "batch.json"
    for body in ['{"source_id":"one","source_id":"two"}', '{"value":NaN}', '[{}]']:
        source.write_text(body)
        with pytest.raises(ValueError):
            read_batch(source)


def test_independent_input_refuses_symlink_file_and_parent(tmp_path):
    actual = tmp_path / "actual"
    actual.mkdir()
    (actual / "batch.json").write_text('{}')
    file_alias = tmp_path / "alias.json"
    file_alias.symlink_to(actual / "batch.json")
    parent_alias = tmp_path / "parent"
    parent_alias.symlink_to(actual, target_is_directory=True)
    for path in [file_alias, parent_alias / "batch.json"]:
        with pytest.raises(ValueError, match="SYMLINK"):
            read_batch(path)


def test_independent_input_refuses_final_symlink_swap(tmp_path, monkeypatch):
    source = tmp_path / "batch.json"
    source.write_text('{}')
    other = tmp_path / "other.json"
    other.write_text('{"private":"SYNTHETIC_NOT_ALLOWED"}')
    original_open = Path.open
    import os
    original_os_open = os.open
    swapped = False

    def swap():
        nonlocal swapped
        if not swapped:
            swapped = True
            source.unlink()
            source.symlink_to(other)

    def swapped_open(path, *args, **kwargs):
        if path == source:
            swap()
        return original_open(path, *args, **kwargs)

    def swapped_os_open(path, *args, **kwargs):
        if Path(path) == source:
            swap()
        return original_os_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", swapped_open)
    monkeypatch.setattr(os, "open", swapped_os_open)
    with pytest.raises((ValueError, OSError)):
        read_batch(source)
    assert swapped


def test_independent_input_byte_cap_is_enforced(tmp_path, monkeypatch):
    import scripts.verify_public_records_batch as cli
    source = tmp_path / "batch.json"
    source.write_bytes(b'{"oversized":"synthetic"}')
    monkeypatch.setattr(cli, "MAX_INPUT_BYTES", 8)
    with pytest.raises(ValueError, match="INPUT_TOO_LARGE"):
        read_batch(source)


def test_independent_report_exclusive_and_no_symlink_parent(tmp_path):
    output = tmp_path / "report.json"
    write_report(output, {"status": "HOLD", "accepted": []})
    before = output.read_bytes()
    with pytest.raises(FileExistsError):
        write_report(output, {"status": "PASS"})
    assert output.read_bytes() == before
    parent = tmp_path / "alias"
    parent.symlink_to(tmp_path, target_is_directory=True)
    with pytest.raises(ValueError, match="SYMLINK"):
        write_report(parent / "another.json", {"status": "PASS"})
    assert not (tmp_path / "another.json").exists()
    assert json.loads(before)["accepted"] == []


def _raw_sha(payload):
    import hashlib
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":"),
                                     allow_nan=False).encode()).hexdigest()


def _independent_batch():
    """Literal expected outputs; never ask the verifier to generate its own oracle."""
    raw = [
        {"ID": "SYNTH-A", "ADDRESS": "10 SYNTHETIC RD", "UNITS": "12"},
        {"ID": "SYNTH-B", "ADDRESS": "20 SYNTHETIC RD", "UNITS": "24"},
    ]
    return {
        "schema_version": 1,
        "manifest": {"source_key": "synthetic_municipal_records", "org_id": "synthetic-org",
                     "record_type": "permit", "source_url": "https://municipal.example.test/records",
                     "scope": "Columbus OH municipal records, January 2024",
                     "captured_at": "2026-01-15T12:00:00+00:00", "source_count_before": 2,
                     "source_count_after": 2, "pagination_complete": True},
        "field_mappings": {"ID": "source_record_id", "ADDRESS": "address", "UNITS": "units"},
        "mapping_rules": [], "defaults": {"city": "Columbus", "state": "OH"},
        "required_fields": ["source_record_id", "address"],
        "source_records": [{"locator": f"page-0-row-{i}", "payload": payload,
                            "content_sha256": _raw_sha(payload)} for i, payload in enumerate(raw)],
        "output_records": [
            {"source_locator": f"page-0-row-{i}", "external_record_id": payload["ID"],
             "source_content_sha256": _raw_sha(payload),
             "values": {"city": "Columbus", "state": "OH", "source_record_id": payload["ID"],
                        "address": payload["ADDRESS"], "units": int(payload["UNITS"])}}
            for i, payload in enumerate(raw)],
    }


def _verify(batch):
    from app.services.ingestion.batch_verification import verify_batch
    return verify_batch(batch)


def _hold_without_accepted(batch):
    report = _verify(batch)
    assert report["status"] == "HOLD"
    assert report["passed"] is False
    assert report["accepted_records"] == []
    assert report["reasons"]
    return report


def test_independent_literal_source_and_output_fixture_passes_deterministically():
    batch = _independent_batch()
    before = json.dumps(batch, sort_keys=True)
    first = _verify(batch)
    assert first["status"] == "PASS"
    assert first["passed"] is True
    assert len(first["accepted_records"]) == 2
    assert first["source_authenticity_verified"] is False
    assert first["source_completeness_verified"] is False
    assert _verify(batch) == first
    assert json.dumps(batch, sort_keys=True) == before


@pytest.mark.parametrize("mutation", ["substituted_id", "substituted_values", "swapped_locator",
                                      "raw_hash", "output_hash", "mapping", "missing_output",
                                      "extra_output", "duplicate_output"])
def test_independent_balanced_counts_never_replace_lineage_validation(mutation):
    import copy
    batch = _independent_batch()
    row = batch["output_records"][1]
    if mutation == "substituted_id":
        row["external_record_id"] = "SYNTH-A"
    elif mutation == "substituted_values":
        row["values"] = copy.deepcopy(batch["output_records"][0]["values"])
    elif mutation == "swapped_locator":
        row["source_locator"] = batch["output_records"][0]["source_locator"]
    elif mutation == "raw_hash":
        batch["source_records"][1]["content_sha256"] = "0" * 64
    elif mutation == "output_hash":
        row["source_content_sha256"] = "0" * 64
    elif mutation == "mapping":
        batch["field_mappings"]["ADDRESS"] = "owner_name"
    elif mutation == "missing_output":
        batch["output_records"].pop()
    elif mutation == "extra_output":
        extra = copy.deepcopy(row)
        extra["source_locator"] = "not-in-source"
        batch["output_records"].append(extra)
    else:
        batch["output_records"].append(copy.deepcopy(row))
    _hold_without_accepted(batch)


@pytest.mark.parametrize("field,value", [("source_count_before", None), ("source_count_after", None),
                                         ("source_count_after", 3), ("source_count_before", True),
                                         ("source_count_after", 2.0), ("pagination_complete", False),
                                         ("pagination_complete", 1)])
def test_independent_missing_changed_or_aliased_counts_hold(field, value):
    batch = _independent_batch()
    batch["manifest"][field] = value
    _hold_without_accepted(batch)


@pytest.mark.parametrize("url", ["file:///tmp/municipal-records", "javascript:alert(1)",
                                 "https://private:password@municipal.example.test/records",
                                 "https://municipal.example.test/records#private-fragment"])
def test_independent_unsafe_source_urls_hold(url):
    batch = _independent_batch()
    batch["manifest"]["source_url"] = url
    report = _hold_without_accepted(batch)
    assert "password" not in json.dumps(report)


def test_independent_ambiguous_stable_id_and_duplicate_locator_hold():
    for mutation in ["stable_id", "locator"]:
        batch = _independent_batch()
        if mutation == "stable_id":
            batch["source_records"][1]["payload"]["ID"] = "SYNTH-A"
            batch["source_records"][1]["content_sha256"] = _raw_sha(batch["source_records"][1]["payload"])
            batch["output_records"][1]["external_record_id"] = "SYNTH-A"
            batch["output_records"][1]["values"]["source_record_id"] = "SYNTH-A"
            batch["output_records"][1]["source_content_sha256"] = batch["source_records"][1]["content_sha256"]
        else:
            batch["source_records"][1]["locator"] = batch["source_records"][0]["locator"]
            batch["output_records"][1]["source_locator"] = batch["source_records"][0]["locator"]
        _hold_without_accepted(batch)


def test_independent_exact_duplicate_is_explicit_and_does_not_duplicate_output():
    import copy
    batch = _independent_batch()
    duplicate = copy.deepcopy(batch["source_records"][0])
    duplicate["locator"] = "page-1-row-0"
    batch["source_records"].append(duplicate)
    batch["manifest"].update(source_count_before=3, source_count_after=3)
    report = _verify(batch)
    assert report["status"] == "PASS"
    assert len(report["accepted_records"]) == 2
    assert report["counts"]["duplicate"] == 1
    duplicates = [row for row in report["rows"] if row.get("canonical_locator")]
    assert len(duplicates) == 1
    assert duplicates[0]["canonical_locator"] == "page-0-row-0"


def test_independent_each_rejected_row_has_reason_without_raw_payload_echo():
    batch = _independent_batch()
    for index, row in enumerate(batch["source_records"]):
        row["payload"].pop("ID")
        row["payload"]["private"] = f"SYNTHETIC_PRIVATE_{index}"
        row["content_sha256"] = _raw_sha(row["payload"])
    batch["output_records"] = []
    report = _hold_without_accepted(batch)
    assert len(report["rows"]) == 2
    assert all(row.get("reason_codes") for row in report["rows"])
    assert "SYNTHETIC_PRIVATE" not in json.dumps(report)


def test_independent_pure_verifier_never_opens_files_processes_or_network(monkeypatch):
    import builtins
    import os
    import socket
    import subprocess

    from app.services.ingestion.batch_verification import verify_batch
    batch = _independent_batch()
    attempts = []

    def deny(*_args, **_kwargs):
        attempts.append(True)
        raise AssertionError("PURE_VERIFIER_ATTEMPTED_IO")

    with monkeypatch.context() as context:
        context.setattr(builtins, "open", deny)
        context.setattr(Path, "open", deny)
        context.setattr(os, "open", deny)
        context.setattr(socket, "socket", deny)
        context.setattr(subprocess, "Popen", deny)
        report = verify_batch(batch)
    assert report["status"] == "PASS"
    assert attempts == []


@pytest.mark.parametrize("transform", ["datetime", "unix_milliseconds"])
def test_independent_mapping_replay_uses_capture_time_not_current_clock(monkeypatch, transform):
    from datetime import datetime, timezone
    from types import SimpleNamespace

    import app.services.ingestion.normalization as normalization
    cutoff = datetime(2020, 1, 1, tzinfo=timezone.utc)
    value = "2020-01-02T00:00:00+00:00" if transform == "datetime" else 1577923200000
    mapping = SimpleNamespace(is_active=True, source_field="DATE", canonical_field="filed_at",
                              transform=transform, transform_options={"max_future_hours": 24},
                              default_value=None)

    def forbidden_clock():
        raise AssertionError("FROZEN_MAPPING_READ_CURRENT_CLOCK")

    monkeypatch.setattr(normalization, "utcnow", forbidden_clock)
    prepared, fields = normalization.prepare_mapped_record({"DATE": value}, [mapping], as_of=cutoff)
    key = next(k for k, field in fields.items() if field == "filed_at")
    assert prepared[key] == datetime(2020, 1, 2, tzinfo=timezone.utc)
    later = "2020-01-02T00:00:00.001+00:00" if transform == "datetime" else value + 1
    prepared, fields = normalization.prepare_mapped_record({"DATE": later}, [mapping], as_of=cutoff)
    key = next(k for k, field in fields.items() if field == "filed_at")
    assert prepared[key] is None
    with pytest.raises(ValueError, match="timezone"):
        normalization.prepare_mapped_record({"DATE": value}, [mapping], as_of=cutoff.replace(tzinfo=None))


@pytest.fixture
def independent_columbus_shards(tmp_path, monkeypatch):
    """Reuse only the existing synthetic source producer, never its verification oracle."""
    from tests.test_unify_columbus_corpus import shards
    return shards.__wrapped__(tmp_path, monkeypatch)


def _shard_inputs(shards):
    preflight, directory = shards
    database = directory / "2024-01.db"
    receipt = json.loads(database.with_suffix(".qualification.json").read_text())
    return preflight, directory, database, receipt, preflight["months"][0]


def test_independent_shard_baseline_has_actual_row_evidence(independent_columbus_shards):
    from app.services.ingestion.shard_verification import verify_shard
    _, _, database, receipt, month = _shard_inputs(independent_columbus_shards)
    before = database.read_bytes()
    report = verify_shard(database, receipt, month)
    assert report["status"] == "PASS"
    assert report["row_count"] == report["verified_rows"] == 1
    assert report["reason_codes"] == []
    assert database.read_bytes() == before
    assert "PRIVATE TEST ADDRESS" not in json.dumps(report)


@pytest.mark.parametrize("statement", [
    "UPDATE permit_records SET external_record_id='SUBSTITUTED-ID'",
    "UPDATE permit_records SET address='SUBSTITUTED ADDRESS'",
    "UPDATE permit_records SET normalization_hash='" + "0" * 64 + "'",
    "UPDATE raw_source_records SET source_id='foreign-source'",
    "UPDATE raw_source_records SET external_record_id='SUBSTITUTED-ID'",
    "UPDATE raw_source_records SET content_hash='" + "0" * 64 + "'",
    "UPDATE source_field_mappings SET canonical_field='owner_name' WHERE canonical_field='address'",
])
def test_independent_balanced_shard_tampering_holds_even_with_updated_file_hash(
    independent_columbus_shards, statement,
):
    import hashlib
    import sqlite3

    from app.services.ingestion.shard_verification import verify_shard
    from scripts.audit_columbus_corpus import audit_corpus
    preflight, directory, database, receipt, month = _shard_inputs(independent_columbus_shards)
    with sqlite3.connect(database) as connection:
        connection.execute(statement)
    receipt["database_sha256"] = hashlib.sha256(database.read_bytes()).hexdigest()
    database.with_suffix(".qualification.json").write_text(json.dumps(receipt))
    report = verify_shard(database, receipt, month)
    assert report["status"] == "HOLD"
    assert report["reason_codes"]
    assert "accepted_records" not in report
    audit = audit_corpus(preflight, directory)
    assert audit["verification"]["status"] == "HOLD"


@pytest.mark.parametrize("field,value", [("provider_count_before", True),
                                         ("provider_count_after", None),
                                         ("provider_count_after", 2),
                                         ("checkpoint", {"offset": 1})])
def test_independent_shard_bad_receipt_cannot_accept(independent_columbus_shards, field, value):
    from app.services.ingestion.shard_verification import verify_shard
    _, _, database, receipt, month = _shard_inputs(independent_columbus_shards)
    receipt[field] = value
    report = verify_shard(database, receipt, month)
    assert report["status"] == "HOLD"
    assert report["reason_codes"]


def test_independent_shard_symlink_and_sqlite_sidecar_refused(independent_columbus_shards, tmp_path):
    from app.services.ingestion.shard_verification import verify_shard
    _, _, database, receipt, month = _shard_inputs(independent_columbus_shards)
    alias = tmp_path / "alias.db"
    alias.symlink_to(database)
    assert verify_shard(alias, receipt, month)["status"] == "HOLD"
    journal = Path(str(database) + "-journal")
    journal.write_bytes(b"SYNTHETIC_INCOMPLETE_TRANSACTION")
    report = verify_shard(database, receipt, month)
    assert report["status"] == "HOLD"
    assert "SQLITE_SIDECAR_PRESENT" in report["reason_codes"]


def test_independent_legacy_counts_do_not_authorize_snapshot_output(tmp_path):
    from scripts.audit_columbus_corpus import audit_corpus
    from scripts.unify_columbus_corpus import build_snapshot
    from tests.test_audit_columbus_corpus import fixture
    directory = tmp_path / "legacy"
    directory.mkdir()
    preflight = fixture(directory)
    audit = audit_corpus(preflight, directory)
    assert audit["audit_passed"] is True
    assert audit["verification"]["status"] == "HOLD"
    output = tmp_path / "must-not-exist.db"
    with pytest.raises(ValueError):
        build_snapshot(preflight, directory, output)
    assert not output.exists()
    assert not output.with_suffix(".snapshot.json").exists()
    assert not list(tmp_path.glob(".columbus-snapshot-*"))


def test_independent_unsupported_regex_never_executes_transform(monkeypatch):
    import app.services.ingestion.batch_verification as verifier
    batch = _independent_batch()
    batch["field_mappings"] = {}
    batch["mapping_rules"] = [
        {"source_field": "ID", "canonical_field": "source_record_id"},
        {"source_field": "ADDRESS", "canonical_field": "address", "transform": "regex_extract",
         "transform_options": {"pattern": "(a+)+$"}},
    ]
    calls = []

    def forbidden(*_args, **_kwargs):
        calls.append(True)
        raise AssertionError("UNSUPPORTED_REGEX_EXECUTED")

    monkeypatch.setattr(verifier, "prepare_mapped_record", forbidden)
    report = _hold_without_accepted(batch)
    assert "UNSUPPORTED_TRANSFORM" in report["reasons"]
    assert calls == []


@pytest.mark.parametrize("value", [True, False, ["SYNTH-A", "SYNTH-B"], {"id": "SYNTH-A"}])
@pytest.mark.parametrize("mapping_style", ["fields", "rules"])
def test_independent_non_scalar_or_boolean_identity_is_not_a_stable_record_id(value, mapping_style):
    batch = _independent_batch()
    row = batch["source_records"][0]
    row["payload"]["ID"] = value
    row["content_sha256"] = _raw_sha(row["payload"])
    output = batch["output_records"][0]
    output["external_record_id"] = str(value)
    output["values"]["source_record_id"] = str(value)
    output["source_content_sha256"] = row["content_sha256"]
    if mapping_style == "rules":
        batch["mapping_rules"] = [{"source_field": key, "canonical_field": field}
                                  for key, field in batch["field_mappings"].items()]
        batch["field_mappings"] = {}
    _hold_without_accepted(batch)


@pytest.mark.parametrize("field,value", [("source_key", "other-municipal-source"),
                                         ("org_id", "other-workspace"),
                                         ("scope", "other-month-or-geography"),
                                         ("captured_at", "2026-01-16T12:00:00+00:00")])
def test_independent_report_cannot_be_reused_across_source_scope_or_capture(field, value):
    batch = _independent_batch()
    before = _verify(batch)
    batch["manifest"][field] = value
    after = _verify(batch)
    assert before["status"] == after["status"] == "PASS"
    assert before != after
