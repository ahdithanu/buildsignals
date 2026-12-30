"""Run the REAL Development Velocity v0 signal cutoff-safely over the Mecklenburg
County known-then permit set, across monthly cutoffs, in an isolated in-memory
SQLite snapshot.

Mirrors ``eval/replay/run.py`` but registers and drives the real
``development-velocity-v0`` method (``run.py`` defaults to the ``numeric_change``
reference toy, which cannot score a date-valued count series). This is the
free, no-PG path: the fixture is loaded straight into in-memory SQLite — no
disposable Postgres, no coverage-attestation / corpus-binding gate (that heavier,
protocol-bound path lives in ``columbus_snapshot.py``).

Offline and deterministic: no network, no real DB, no production data. The firing
threshold is read from the predeclared, hashed thresholds file and folded into
``run_fingerprint`` via ``series.params``; it is never hardcoded here.

    python -m eval.replay.mecknc_run

See docs/signals/2026-12-25-mecknc-dv-backtest.md for the measured result and its
honest limits (coverage-ramp confound + the activity_baseline cumulative-cohort
row cap). The 0-100 score remains an UNVALIDATED research output.
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

import app.models  # noqa: E402,F401  (registers every table on Base.metadata)
from app.db import Base  # noqa: E402
from eval.replay.driver import BaselineRun, replay  # noqa: E402
from eval.replay.manifest import freeze, load_fixture, load_thresholds  # noqa: E402
from eval.replay.metrics import evaluate  # noqa: E402
import eval.replay.dv_signal as dv  # noqa: E402  (registers development-velocity-v0)

FIXTURE = ROOT / "eval/replay/fixtures/mecknc_known_then/devvelocity_v0_known_then.mecknc.jsonl"
THRESHOLDS = ROOT / "eval/replay/fixtures/thresholds.devvelocity-v0.json"
OUT = ROOT / "eval" / "replay_results"

# Baseline cohort kwargs (no as_of; the driver supplies as_of=T per cutoff).
BASELINE_PARAMS = {
    "sources": [{"source_id": "src-mecknc-building-permits", "methodology_version": "permit-v1"}],
    "city": "Mecklenburg County",
    "state": "NC",
    "attribute": "permit.issued_at",
    "period_days": 30,
    "baseline_periods": 6,
    "reporting_lag_days": 7,
    "minimum_baseline_records": 20,
}


def _monthly_cutoffs(recorded: list[datetime]) -> list[datetime]:
    """First-of-month cutoffs, starting 7 months after the earliest record so a
    full 6-window (180d) baseline plus one current window exists before the first."""
    lo, hi = min(recorded), max(recorded)
    y, m = lo.year, lo.month + 7
    y += (m - 1) // 12
    m = (m - 1) % 12 + 1
    cutoffs: list[datetime] = []
    while (y, m) <= (hi.year, hi.month):
        cutoffs.append(datetime(y, m, 1, tzinfo=timezone.utc))
        m += 1
        if m > 12:
            m, y = 1, y + 1
    return cutoffs


def main() -> int:
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    db = sessionmaker(bind=engine)()
    try:
        loaded = load_fixture(db, FIXTURE)
        thresholds, _ = load_thresholds(THRESHOLDS)
        recorded = [
            datetime.fromisoformat(json.loads(line)["recorded_at"])
            for line in FIXTURE.open() if line.strip()
        ]
        cutoffs = _monthly_cutoffs(recorded)

        series = dv.dv_series(loaded, thresholds=thresholds, baseline_params=BASELINE_PARAMS)
        manifest = freeze(
            db, method_id=dv.DV_METHOD_ID, method_version=dv.DV_METHOD_VERSION,
            series=series, cutoffs=cutoffs, thresholds=thresholds,
            data_scope="local_fixture", created_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
        )
        run = replay(
            db, method_id=dv.DV_METHOD_ID, method_version=dv.DV_METHOD_VERSION,
            cutoffs=cutoffs, series=series, manifest=manifest,
        )
        repro = replay(
            db, method_id=dv.DV_METHOD_ID, method_version=dv.DV_METHOD_VERSION,
            cutoffs=cutoffs, series=series, manifest=manifest,
        )
        baseline = BaselineRun(crossings=(), move=float(thresholds["baseline_move"]["value"]))
        metrics = evaluate(run, baseline=baseline, thresholds=thresholds, repro_run=repro)

        statuses = Counter(s.status for s in run.signals)
        scored = sorted(s.value for s in run.signals if s.value is not None)
        print(f"observations          = {len(loaded.observation_ids)}")
        print(f"cutoffs               = {len(cutoffs)} monthly, {cutoffs[0].date()} .. {cutoffs[-1].date()}")
        print(f"run_fingerprint       = {run.run_fingerprint}")
        print(f"reproducible          = {run.run_fingerprint == repro.run_fingerprint}")
        print(f"status breakdown      = {dict(statuses)}")
        if scored:
            print(f"score min/median/max  = {scored[0]:.1f} / {scored[len(scored)//2]:.1f} / {scored[-1]:.1f}")
        print(f"signal_frequency      = {json.dumps(metrics['signal_frequency'])}")

        OUT.mkdir(parents=True, exist_ok=True)
        out_dir = OUT / manifest.run_id
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "manifest.json").write_text(json.dumps(manifest.to_json(), sort_keys=True, indent=2))
        (out_dir / "metrics.json").write_text(json.dumps(metrics, sort_keys=True, indent=2))
        with (out_dir / "signals.jsonl").open("w") as handle:
            for signal in run.signals:
                handle.write(json.dumps(signal.canonical(), sort_keys=True) + "\n")
        print(f"Wrote {out_dir}/manifest.json, metrics.json, signals.jsonl")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
