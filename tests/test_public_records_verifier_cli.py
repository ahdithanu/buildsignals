"""CLI acceptance and deterministic source-time replay, using synthetic records."""
import json
from copy import deepcopy
from datetime import datetime, timezone
from types import SimpleNamespace

from app.services.ingestion.normalization import prepare_mapped_record
from scripts.benchmark_public_records_verifier import synthetic_batches
from scripts.verify_public_records_batch import main


def test_cli_accepts_verified_batch_and_exclusively_writes_receipt(tmp_path, capsys):
    source = tmp_path / "batch.json"
    source.write_text(json.dumps(synthetic_batches(1, 3)[0]))
    receipt = tmp_path / "report.json"
    assert main(["--input", str(source), "--report", str(receipt)]) == 0
    report = json.loads(receipt.read_text())
    assert report["status"] == "PASS"
    assert len(report["accepted_records"]) == 3
    original = receipt.read_bytes()
    assert main(["--input", str(source), "--report", str(receipt)]) == 2
    assert receipt.read_bytes() == original
    assert "INPUT_OR_REPORT_REFUSED" in capsys.readouterr().out


def test_cli_reports_hold_without_accepting_unreconciled_rows(tmp_path, capsys):
    batch = deepcopy(synthetic_batches(1, 3)[0])
    batch["manifest"]["source_count_after"] = 4
    path = tmp_path / "bad.json"
    path.write_text(json.dumps(batch))
    assert main(["--input", str(path)]) == 2
    report = json.loads(capsys.readouterr().out)
    assert report["status"] == "HOLD"
    assert report["accepted_records"] == []
    assert report["reasons"]


def test_mapping_future_guard_replays_at_capture_time():
    rule = SimpleNamespace(source_field="filed", canonical_field="filed_at", is_active=True,
                           transform="unix_milliseconds", transform_options={"max_future_hours": 0},
                           default_value=None)
    payload = {"filed": 1735689600000}  # 2025-01-01 UTC
    early = datetime(2024, 1, 1, tzinfo=timezone.utc)
    late = datetime(2026, 1, 1, tzinfo=timezone.utc)
    before, fields = prepare_mapped_record(payload, [rule], as_of=early)
    after, _ = prepare_mapped_record(payload, [rule], as_of=late)
    assert before[next(iter(fields))] is None
    assert after[next(iter(fields))] == datetime(2025, 1, 1, tzinfo=timezone.utc)
    assert prepare_mapped_record(payload, [rule], as_of=early) == (before, fields)


def test_mapping_reference_time_must_be_aware():
    import pytest

    with pytest.raises(ValueError, match="timezone-aware"):
        prepare_mapped_record({}, [], as_of=datetime(2024, 1, 1))
