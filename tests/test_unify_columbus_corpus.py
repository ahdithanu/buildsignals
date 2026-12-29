import json
import sqlite3
from datetime import date

import pytest

from app.services.ingestion.connectors.base import FetchEnvelope
from scripts.columbus_corpus_capture import capture_batch
from scripts.columbus_corpus_preflight import build_report
from scripts.unify_columbus_corpus import build_snapshot

KEY = "columbus_oh_site_engineering_applications"


@pytest.fixture
def shards(tmp_path, monkeypatch):
    class Client:
        def get_json(self, *args, **kwargs):
            return {"count": 1}
    preflight = build_report(KEY, date(2024, 1, 1), date(2024, 3, 1), client=Client())
    monkeypatch.setattr("app.services.ingestion.historical_intake.provider_count", lambda *_: 1)
    counter = iter([1, 2])
    def fetch(*_args, **_kwargs):
        month = next(counter)
        return FetchEnvelope(source="arcgis_featureserver", records=({
            "OBJECTID": month, "B1_ALT_ID": f"TEST-{month}", "SITE_ADDRESS": "PRIVATE TEST ADDRESS",
            "B1_FILE_DD": 1704067200000 if month == 1 else 1706745600000,
            "B1_PER_TYPE": "Site Compliance Plan", "B1_APPL_STATUS": "Submitted",
        },), has_more=False, checkpoint=None)
    monkeypatch.setattr("app.services.ingestion.connectors.arcgis.ArcGISFeatureServerConnector.fetch", fetch)
    directory = tmp_path / "shards"
    capture_batch(preflight, directory, capture=True)
    return preflight, directory


def test_preserves_evidence_timestamps_payload_events_and_digest(shards, tmp_path):
    preflight, directory = shards
    output = tmp_path / "unified.db"
    manifest = build_snapshot(preflight, directory, output)
    again = build_snapshot(preflight, directory, tmp_path / "again.db")
    assert manifest["content_sha256"] == again["content_sha256"]
    assert manifest["counts"]["permit_records"] == 2
    assert manifest["known_then_verified"] is False
    assert "PRIVATE TEST ADDRESS" not in json.dumps(manifest)
    with sqlite3.connect(output) as unified:
        assert unified.execute("SELECT count(DISTINCT organization_id) FROM temporal_observations").fetchone()[0] == 1
        for shard in directory.glob("*.db"):
            with sqlite3.connect(shard) as original:
                for table, columns in [
                    ("raw_source_records", "id,payload,content_hash,received_at,source_updated_at"),
                    ("temporal_observations", "id,value,recorded_at,first_observed_at,effective_at,content_hash"),
                    ("temporal_events", "id,event_type,occurred_at,recorded_at"),
                    ("permit_events", "id,event_type,occurred_at,attributes"),
                ]:
                    for row in original.execute(f"SELECT {columns} FROM {table}"):
                        assert unified.execute(f"SELECT {columns} FROM {table} WHERE id=?", (row[0],)).fetchone() == row
        assert unified.execute("PRAGMA foreign_key_check").fetchall() == []
    with pytest.raises(FileExistsError):
        build_snapshot(preflight, directory, output)


def test_missing_month_refused_without_final_artifact(shards, tmp_path):
    preflight, directory = shards
    (directory / "2024-02.qualification.json").unlink()
    with pytest.raises(ValueError):
        build_snapshot(preflight, directory, tmp_path / "bad.db")
    assert not (tmp_path / "bad.db").exists()


def test_forged_receipt_refused(shards, tmp_path):
    preflight, directory = shards
    path = directory / "2024-02.qualification.json"
    receipt = json.loads(path.read_text())
    receipt["scope_sha256"] = "forged"
    path.write_text(json.dumps(receipt))
    with pytest.raises(ValueError):
        build_snapshot(preflight, directory, tmp_path / "bad.db")


def test_duplicate_completed_month_refused(shards, tmp_path):
    import shutil

    preflight, directory = shards
    duplicate = directory / "duplicate"
    duplicate.mkdir()
    original = directory / "2024-01.db"
    copied = duplicate / "2024-01.db"
    shutil.copyfile(original, copied)
    receipt = json.loads(original.with_suffix(".qualification.json").read_text())
    receipt["database"] = str(copied.resolve())
    copied.with_suffix(".qualification.json").write_text(json.dumps(receipt))
    with pytest.raises(ValueError, match="Duplicate"):
        build_snapshot(preflight, directory, tmp_path / "bad.db")
    assert not (tmp_path / "bad.db").exists()


def _mutate_shard(directory, statement, parameters=()):
    database = directory / "2024-01.db"
    with sqlite3.connect(database) as connection:
        connection.execute(statement, parameters)
    receipt_path = database.with_suffix(".qualification.json")
    receipt = json.loads(receipt_path.read_text())
    # Rehashing a declaration cannot manufacture row-level evidence.
    from scripts.columbus_corpus_capture import _file_hash
    receipt["database_sha256"] = _file_hash(database)
    receipt_path.write_text(json.dumps(receipt))


def test_full_ingestion_rows_are_verified(shards):
    from scripts.audit_columbus_corpus import audit_corpus
    preflight, directory = shards
    result = audit_corpus(preflight, directory)
    assert result["verification"]["status"] == "PASS"
    assert all(month["verification"]["verified_rows"] == 1 for month in result["months"])
    assert "PRIVATE TEST ADDRESS" not in json.dumps(result)


@pytest.mark.parametrize("statement,parameters", [
    ("UPDATE permit_records SET address=?", ("SYNTHETIC ALTERED",)),
    ("UPDATE raw_source_records SET content_hash=?", ("0" * 64,)),
    ("UPDATE raw_source_records SET source_id=?", ("foreign-source",)),
    ("UPDATE permit_records SET latest_raw_record_id=?", ("missing-raw",)),
    ("UPDATE source_field_mappings SET canonical_field='description' WHERE canonical_field='address'", ()),
    ("UPDATE ingestion_runs SET checkpoint=?", ('{"offset":1}',)),
    ("UPDATE permit_records SET is_active=0", ()),
    ("UPDATE permit_records SET first_seen_at=?", ("2000-01-01T00:00:00",)),
])
def test_row_lineage_and_values_hold_without_output(shards, tmp_path, statement, parameters):
    from scripts.audit_columbus_corpus import audit_corpus
    preflight, directory = shards
    _mutate_shard(directory, statement, parameters)
    result = audit_corpus(preflight, directory)
    assert result["verification"]["status"] == "HOLD"
    output = tmp_path / "refused.db"
    with pytest.raises(ValueError, match="row-level verification"):
        build_snapshot(preflight, directory, output)
    assert not output.exists()
    assert not output.with_suffix(".snapshot.json").exists()


def test_full_schema_legacy_hashless_receipt_is_not_row_qualified(shards, tmp_path):
    from scripts.audit_columbus_corpus import audit_corpus
    preflight, directory = shards
    path = directory / "2024-01.qualification.json"
    receipt = json.loads(path.read_text())
    receipt.pop("database_sha256")
    path.write_text(json.dumps(receipt))
    result = audit_corpus(preflight, directory)
    assert result["audit_passed"] is True
    assert result["verification"]["status"] == "HOLD"
    assert "DATABASE_HASH_UNPINNED_OR_MISMATCH" in result["months"][0]["verification"]["reason_codes"]
    with pytest.raises(ValueError, match="row-level verification"):
        build_snapshot(preflight, directory, tmp_path / "unpinned.db")
    assert not (tmp_path / "unpinned.db").exists()


def test_adapter_refuses_regex_before_normalizer(shards, monkeypatch):
    from app.services.ingestion.shard_verification import verify_shard
    from scripts.columbus_corpus_capture import _file_hash
    preflight, directory = shards
    database = directory / "2024-01.db"
    receipt = json.loads(database.with_suffix(".qualification.json").read_text())
    rule = next(rule for rule in receipt["scope"]["field_mappings"] if rule["canonical_field"] == "address")
    rule["transform"] = "regex_extract"
    rule["transform_options"] = {"pattern": "(a+)+$"}
    with sqlite3.connect(database) as connection:
        connection.execute("UPDATE source_field_mappings SET transform=?,transform_options=? WHERE canonical_field='address'",
                           (rule["transform"], json.dumps(rule["transform_options"])))
    receipt["database_sha256"] = _file_hash(database)
    month = {**preflight["months"][0], "scope": receipt["scope"]}
    def forbidden(*args, **kwargs):
        raise RuntimeError("normalizer must not execute")
    monkeypatch.setattr("app.services.ingestion.shard_verification.prepare_mapped_record", forbidden)
    result = verify_shard(database, receipt, month)
    assert result["status"] == "HOLD"
    assert "UNSUPPORTED_TRANSFORM" in result["reason_codes"]
    assert result["verified_rows"] == 0


def test_sqlite_decimal_format_replays_without_accepting_rounding(tmp_path, monkeypatch):
    from app.schemas.ingestion import FieldMappingCreate
    from app.services.ingestion.historical_intake import historical_entry, run_local_intake
    from app.services.ingestion.shard_verification import verify_shard
    from scripts.columbus_corpus_capture import _file_hash
    entry = historical_entry(KEY, date(2024, 1, 1), date(2024, 2, 1))
    entry.field_mappings.append(FieldMappingCreate(source_field="OBJECTID", canonical_field="valuation"))
    monkeypatch.setattr("app.services.ingestion.historical_intake.provider_count", lambda *_: 1)
    def fetch(*_args, **_kwargs):
        return FetchEnvelope(source="arcgis_featureserver", records=({
            "OBJECTID": "1000.00", "B1_ALT_ID": "SYNTHETIC-DECIMAL", "SITE_ADDRESS": "SYNTHETIC",
            "B1_FILE_DD": 1704067200000, "B1_PER_TYPE": "Site Compliance Plan",
            "B1_APPL_STATUS": "Submitted",
        },), has_more=False, checkpoint=None)
    monkeypatch.setattr("app.services.ingestion.connectors.arcgis.ArcGISFeatureServerConnector.fetch", fetch)
    database = tmp_path / "decimal.db"
    receipt = run_local_intake(database, entry)
    month = {"scope": receipt["scope"]}
    result = verify_shard(database, receipt, month)
    assert result["status"] == "PASS"
    assert result["verified_rows"] == 1
    assert verify_shard(database, receipt, month) == result
    with sqlite3.connect(database) as connection:
        assert connection.execute("SELECT valuation FROM permit_records").fetchone()[0] == 1000
        connection.execute("UPDATE permit_records SET valuation=1000.01")
    receipt["database_sha256"] = _file_hash(database)
    rounded = verify_shard(database, receipt, month)
    assert rounded["status"] == "HOLD"
    assert "CANONICAL_VALUES_MISMATCH" in rounded["reason_codes"]
