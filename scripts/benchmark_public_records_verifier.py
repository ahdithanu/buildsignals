"""Local synthetic verifier comparison; no durable queue, capture or paid APIs."""
from __future__ import annotations

import argparse
import hashlib
import json
import multiprocessing
import os
import platform
import statistics
import sys
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from pathlib import Path


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                     allow_nan=False).encode()).hexdigest()


def synthetic_batches(count=20, size=100):
    """Same immutable logical input for both modes, including deliberate bad records."""
    batches = []
    for batch_number in range(count):
        source, output = [], []
        for row in range(size):
            identity = f"SYNTHETIC-{batch_number}-{row}"
            payload = {"id": identity, "address": f"{row} Synthetic Example Street"}
            locator = f"row:{row + 1}"
            source.append({"locator": locator, "payload": payload, "content_sha256": digest(payload)})
            output.append({"source_locator": locator, "external_record_id": identity,
                           "source_content_sha256": digest(payload),
                           "values": {"source_record_id": identity, "address": payload["address"]}})
        batch = {"schema_version": 1, "source_key": "synthetic_municipal_data",
                 "org_id": "synthetic-org", "record_type": "permit",
                 "source_url": "https://example.gov/public-records", "scope": f"synthetic-batch:{batch_number}",
                 "captured_at": "2026-01-01T12:00:00+00:00", "source_count_before": size,
                 "source_count_after": size, "pagination_complete": True,
                 "field_mappings": {"id": "source_record_id", "address": "address"},
                 "defaults": {}, "required_fields": ["address"],
                 "source_records": source, "output_records": output}
        batch = {"schema_version": batch.pop("schema_version"), "manifest": {
            key: batch.pop(key) for key in ["source_key", "org_id", "record_type", "source_url", "scope",
                                            "captured_at", "source_count_before", "source_count_after",
                                            "pagination_complete"]}, **batch}
        if batch_number % 10 == 3:
            batch["manifest"]["source_count_after"] += 1
        elif batch_number % 10 == 7:
            output[0]["values"]["address"] = "DELIBERATELY INCORRECT"
        elif batch_number % 10 == 9:
            source[0]["payload"].pop("id")
            source[0]["content_sha256"] = digest(source[0]["payload"])
        elif batch_number % 10 == 5 and size > 1:
            source[-1] = {**deepcopy(source[-2]), "locator": source[-1]["locator"]}
            output.pop()
        batches.append(batch)
    return batches


def verify_job(batch):
    from app.services.ingestion.batch_verification import verify_batch

    attempts = []

    def audit(event, args):
        if event in {"socket.connect", "socket.getaddrinfo", "socket.bind"}:
            attempts.append(event)
            raise RuntimeError("BENCHMARK_NETWORK_REFUSED")

    # Installed after imports; checks verifier execution, not OS process startup.
    sys.addaudithook(audit)
    started = time.process_time()
    result = verify_batch(batch)
    return {"input_sha256": digest(batch), "worker_pid": os.getpid(),
            "status": result["status"], "counts": result["counts"],
            "accepted_output_records": len(result["accepted_records"]),
            "report_sha256": digest(result), "cpu_seconds": time.process_time() - started,
            "network_attempts": attempts,
            "rejected_output_rows": sum(bool(row["reason_codes"]) for row in result["output_rows"])}


def source_pins():
    root = Path(__file__).resolve().parents[1]
    return {name: hashlib.sha256((root / name).read_bytes()).hexdigest() for name in [
        "scripts/benchmark_public_records_verifier.py",
        "app/schemas/ingestion_verification.py",
        "app/services/ingestion/batch_verification.py",
        "app/services/ingestion/normalization.py"]}


def compare(*, batches=20, rows=100, repeats=3):
    before = source_pins()
    fixture = synthetic_batches(batches, rows)
    trials = []
    reference = None
    for workers in [1, 5]:
        for trial in range(repeats):
            started = time.perf_counter()
            with ProcessPoolExecutor(max_workers=workers,
                                     mp_context=multiprocessing.get_context("spawn")) as pool:
                results = list(pool.map(verify_job, fixture))
            elapsed = time.perf_counter() - started
            pins = [result["report_sha256"] for result in results]
            if reference is None:
                reference = pins
            if ([result["input_sha256"] for result in results] != [digest(b) for b in fixture]
                    or pins != reference or any(result["network_attempts"] for result in results)):
                raise ValueError("NONDETERMINISTIC_OR_NETWORKED_VERIFICATION")
            trials.append({"workers": workers, "trial": trial + 1,
                           "observed_executing_workers": len({r["worker_pid"] for r in results}),
                           "tasks_per_executing_worker": sorted(Counter(r["worker_pid"] for r in results).values()),
                           "batch_input_digests": [r["input_sha256"] for r in results],
                           "wall_seconds_including_process_startup": elapsed,
                           "verification_cpu_seconds": sum(r["cpu_seconds"] for r in results),
                           "pass_batches": sum(r["status"] == "PASS" for r in results),
                           "hold_batches": sum(r["status"] == "HOLD" for r in results),
                           "accepted_output_records": sum(r["accepted_output_records"] for r in results),
                           "rejected_rows": sum(r["counts"]["rejected"] for r in results),
                           "duplicate_occurrences": sum(r["counts"]["duplicate"] for r in results),
                           "held_candidate_rows": sum(r["counts"]["candidate"] for r in results),
                           "rejected_output_rows": sum(r["rejected_output_rows"] for r in results),
                           "network_attempts": [], "report_digests": pins})
    if source_pins() != before:
        raise ValueError("VERIFIER_SOURCE_CHANGED_DURING_COMPARISON")
    return {"schema_version": 1, "input_sha256": digest(fixture), "synthetic_only": True,
            "batches": batches, "rows_per_batch": rows, "repeats": repeats,
            "benchmark_source_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "verification_sources_sha256": before,
            "source_pins_unchanged_after_comparison": True,
            "python": platform.python_version(), "platform": platform.platform(), "trials": trials,
            "median_wall_seconds": {str(w): statistics.median(
                t["wall_seconds_including_process_startup"] for t in trials if t["workers"] == w
            ) for w in [1, 5]}, "monetary_cost": None,
            "cost_status": "NOT_MEASURED_HOST_BILLING_UNAVAILABLE",
            "limitations": "Synthetic verifier processes only; no queue throughput, live source accuracy, "
                            "production contention, retry recovery or five-worker reliability claim."}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    result = compare()
    with args.output.open("x") as output:
        json.dump(result, output, sort_keys=True, indent=2, allow_nan=False)
        output.write("\n")
    print(json.dumps({key: value for key, value in result.items() if key != "trials"}, sort_keys=True))


if __name__ == "__main__":
    main()
