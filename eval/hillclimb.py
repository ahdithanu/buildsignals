"""Hillclimb ledger: record each eval change as a measured, revertable hypothesis.

No model calls. This module only summarizes and compares bench results
(``EvalResult`` dataclasses or the plain dicts in ``results_full.jsonl``), so the
whole loop is provable on the free ``deterministic`` arm before any paid run.

The ratchet rule (see the proposal): a change is ``kept`` only if it does not
regress any task's accuracy and does not raise the API-error rate; otherwise it
is ``reverted``.

See ``docs/signals/2026-12-01-build-eval-hillclimb-proposal.md``.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import asdict, is_dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

HERE = Path(__file__).resolve().parent
LEDGER_PATH = HERE / "hillclimb_log.jsonl"

# Rows in these statuses count toward accuracy; api_error is tracked separately.
_SCORED_STATUSES = {"ok", "check_fail"}


def _as_dict(row: Any) -> dict[str, Any]:
    if isinstance(row, dict):
        return row
    if is_dataclass(row):
        return asdict(row)
    raise TypeError(f"Unsupported result row: {type(row)!r}")


def _rows(results: Iterable[Any]) -> list[dict[str, Any]]:
    return [_as_dict(row) for row in results]


def _round(value: float | None, places: int = 4) -> float | None:
    return None if value is None else round(value, places)


def digest(results: Iterable[Any]) -> dict[str, Any]:
    """Summarize a bench run into a comparable, stable digest.

    Reports accuracy per task (excluding ``api_error`` rows), the API-error
    rate, mean cost per 1k calls, and a content hash that changes if any
    model/example/run output changes byte-for-byte.
    """

    rows = _rows(results)
    scored = [r for r in rows if r.get("status") in _SCORED_STATUSES]

    by_task_total: dict[str, int] = {}
    by_task_passed: dict[str, int] = {}
    for r in scored:
        task = r.get("task", "")
        by_task_total[task] = by_task_total.get(task, 0) + 1
        if r.get("passed"):
            by_task_passed[task] = by_task_passed.get(task, 0) + 1

    accuracy_by_task = {
        task: _round(by_task_passed.get(task, 0) / total)
        for task, total in sorted(by_task_total.items())
    }

    api_error_rate = _round(
        sum(1 for r in rows if r.get("status") == "api_error") / len(rows)
    ) if rows else None

    costs = [r["cost"] for r in rows if isinstance(r.get("cost"), (int, float))]
    cost_per_1k = _round(sum(costs) / len(costs) * 1000, 6) if costs else None

    # Hash the actual outputs so a digest also detects silent output drift,
    # not only pass/fail changes. Prefer full_actual; fall back to actual.
    hasher = hashlib.sha256()
    for r in sorted(
        rows,
        key=lambda r: (r.get("model", ""), r.get("example_id", ""), r.get("run", 0)),
    ):
        content = r.get("full_actual") or r.get("actual") or ""
        hasher.update(
            f"{r.get('model','')}|{r.get('example_id','')}|{r.get('run',0)}|{content}\n".encode()
        )

    return {
        "n_scored": len(scored),
        "n_rows": len(rows),
        "accuracy_by_task": accuracy_by_task,
        "api_error_rate": api_error_rate,
        "cost_per_1k": cost_per_1k,
        "content_sha256": hasher.hexdigest(),
    }


def delta(baseline: dict[str, Any], candidate: dict[str, Any]) -> dict[str, Any]:
    """Compute candidate-minus-baseline deltas from two digests."""

    tasks = set(baseline.get("accuracy_by_task", {})) | set(
        candidate.get("accuracy_by_task", {})
    )
    delta_accuracy = {
        task: _round(
            candidate.get("accuracy_by_task", {}).get(task, 0.0)
            - baseline.get("accuracy_by_task", {}).get(task, 0.0)
        )
        for task in sorted(tasks)
    }

    def _diff(key: str, places: int = 4) -> float | None:
        b, c = baseline.get(key), candidate.get(key)
        if b is None or c is None:
            return None
        return _round(c - b, places)

    return {
        "delta_accuracy_by_task": delta_accuracy,
        "delta_api_error_rate": _diff("api_error_rate"),
        "delta_cost_per_1k": _diff("cost_per_1k", 6),
    }


def verdict(delta_record: dict[str, Any]) -> str:
    """Apply the ratchet: keep only if nothing regressed."""

    if any(d < 0 for d in delta_record.get("delta_accuracy_by_task", {}).values()):
        return "reverted"
    api_delta = delta_record.get("delta_api_error_rate")
    if api_delta is not None and api_delta > 0:
        return "reverted"
    return "kept"


def build_entry(
    *,
    hypothesis: str,
    change: str,
    baseline: dict[str, Any],
    candidate: dict[str, Any],
    notes: str = "",
    ts: str | None = None,
) -> dict[str, Any]:
    delta_record = delta(baseline, candidate)
    return {
        "ts": ts or datetime.now(timezone.utc).isoformat(),
        "hypothesis": hypothesis,
        "change": change,
        "baseline_results_digest": baseline,
        "candidate_results_digest": candidate,
        **delta_record,
        "verdict": verdict(delta_record),
        "notes": notes,
    }


def record(
    *,
    hypothesis: str,
    change: str,
    baseline: dict[str, Any],
    candidate: dict[str, Any],
    notes: str = "",
    ts: str | None = None,
    path: Path = LEDGER_PATH,
) -> dict[str, Any]:
    """Append one ledger entry (newline-delimited JSON) and return it."""

    entry = build_entry(
        hypothesis=hypothesis,
        change=change,
        baseline=baseline,
        candidate=candidate,
        notes=notes,
        ts=ts,
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, sort_keys=True) + "\n")
    return entry


def load_results_full(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with Path(path).open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", required=True, help="baseline results_full.jsonl")
    parser.add_argument("--candidate", required=True, help="candidate results_full.jsonl")
    parser.add_argument("--hypothesis", default="")
    parser.add_argument("--change", default="")
    parser.add_argument("--notes", default="")
    parser.add_argument(
        "--record",
        action="store_true",
        help=f"append the entry to {LEDGER_PATH.name} (otherwise just print it)",
    )
    args = parser.parse_args(argv)

    baseline = digest(load_results_full(Path(args.baseline)))
    candidate = digest(load_results_full(Path(args.candidate)))

    if args.record:
        entry = record(
            hypothesis=args.hypothesis,
            change=args.change,
            baseline=baseline,
            candidate=candidate,
            notes=args.notes,
        )
    else:
        entry = build_entry(
            hypothesis=args.hypothesis,
            change=args.change,
            baseline=baseline,
            candidate=candidate,
            notes=args.notes,
        )
    print(json.dumps(entry, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
