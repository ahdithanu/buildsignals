from __future__ import annotations

import json

from eval import bench, hillclimb


def _deterministic_results():
    """Run the free deterministic arm over the golden set -> real EvalResults."""
    examples = bench._load_jsonl(bench.GOLDEN_PATH)  # noqa: SLF001
    return [
        bench._run_one(None, "deterministic", example, 1)  # noqa: SLF001
        for example in examples
    ]


def test_digest_summarizes_accuracy_cost_and_is_stable():
    results = _deterministic_results()

    first = hillclimb.digest(results)
    second = hillclimb.digest(results)

    assert first == second  # pure function, no timestamps
    assert set(first["accuracy_by_task"]) == {"score", "enrich", "memo"}
    assert first["api_error_rate"] == 0.0  # deterministic arm never calls an API
    assert first["cost_per_1k"] == 0.0
    assert len(first["content_sha256"]) == 64
    assert first["n_scored"] == len(results)


def test_digest_content_hash_changes_when_output_changes():
    results = _deterministic_results()
    baseline = hillclimb.digest(results)

    mutated = [bench.EvalResult(**{**vars(results[0]), "full_actual": "different output"})]
    mutated += results[1:]

    assert hillclimb.digest(mutated)["content_sha256"] != baseline["content_sha256"]


def test_verdict_reverts_on_any_task_accuracy_regression():
    baseline = {"accuracy_by_task": {"score": 0.8, "memo": 0.6}, "api_error_rate": 0.0,
                "cost_per_1k": 0.0}
    candidate = {"accuracy_by_task": {"score": 0.9, "memo": 0.5}, "api_error_rate": 0.0,
                 "cost_per_1k": 0.0}

    delta = hillclimb.delta(baseline, candidate)

    assert delta["delta_accuracy_by_task"] == {"memo": -0.1, "score": 0.1}
    assert hillclimb.verdict(delta) == "reverted"


def test_verdict_reverts_when_api_error_rate_rises():
    baseline = {"accuracy_by_task": {"score": 0.8}, "api_error_rate": 0.0, "cost_per_1k": 0.0}
    candidate = {"accuracy_by_task": {"score": 0.8}, "api_error_rate": 0.1, "cost_per_1k": 0.0}

    assert hillclimb.verdict(hillclimb.delta(baseline, candidate)) == "reverted"


def test_verdict_keeps_improvement_with_no_regression():
    baseline = {"accuracy_by_task": {"score": 0.8, "memo": 0.6}, "api_error_rate": 0.1,
                "cost_per_1k": 1.0}
    candidate = {"accuracy_by_task": {"score": 0.9, "memo": 0.6}, "api_error_rate": 0.05,
                 "cost_per_1k": 1.5}

    assert hillclimb.verdict(hillclimb.delta(baseline, candidate)) == "kept"


def test_record_appends_entry_with_required_fields(tmp_path):
    ledger = tmp_path / "hillclimb_log.jsonl"
    results = _deterministic_results()
    baseline = hillclimb.digest(results)
    candidate = hillclimb.digest(results)  # identical run -> no regression

    entry = hillclimb.record(
        hypothesis="no-op self-comparison proves the ledger on the deterministic arm",
        change="none (deterministic arm vs itself)",
        baseline=baseline,
        candidate=candidate,
        notes="free proof, no model call",
        path=ledger,
    )

    assert entry["verdict"] == "kept"
    for key in (
        "ts", "hypothesis", "change", "baseline_results_digest",
        "candidate_results_digest", "delta_accuracy_by_task",
        "delta_api_error_rate", "delta_cost_per_1k", "verdict", "notes",
    ):
        assert key in entry

    written = [json.loads(line) for line in ledger.read_text().splitlines() if line]
    assert len(written) == 1
    assert written[0]["verdict"] == "kept"
