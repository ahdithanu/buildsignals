"""Run the REAL Development Velocity v0 signal cutoff-safely over the NYC DOB
(Queens, New Building) known-then set, across monthly cutoffs in a stable band,
in an isolated in-memory SQLite snapshot.

Companion to eval/replay/mecknc_run.py. Same design (real development-velocity-v0
method, in-memory SQLite, no PG, predeclared+hashed firing threshold folded into
run_fingerprint). The difference is the cohort: NYC DOB Queens new-building job
issuances have dense, stable multi-decade coverage with genuine economic variation
(2004-2007 boom, 2008 crash), so a firing reflects activity, not source onboarding
— the confound that made the Mecklenburg result a HOLD.

Cutoffs are restricted to the documented stable band 2001-01 .. 2019-12 (excludes
the 1989-1999 onboarding ramp, the COVID-19 2020 construction shutdown, and the
post-2021 DOB NOW migration taper). Cumulative cohort stays under activity_baseline's
50k MAX_HISTORY_ROWS cap across the whole band, so every cutoff is evaluable.

Offline/deterministic: no network, no real DB, no production data. The 0-100 score
remains an UNVALIDATED research output.

    python -m eval.replay.nyc_queens_nb_run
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

import app.models  # noqa: E402,F401
import eval.replay.dv_signal as dv  # noqa: E402  (registers development-velocity-v0)
from app.db import Base  # noqa: E402
from eval.replay.driver import BaselineRun, replay  # noqa: E402
from eval.replay.dv_outcomes import (  # noqa: E402
    METRICS_OUTCOME_PROJECTION,
    compute_sustained_outcomes,
    corpus_end,
)
from eval.replay.evaluate import evaluate_outcomes, load_protocol  # noqa: E402
from eval.replay.manifest import freeze, load_fixture, load_thresholds  # noqa: E402
from eval.replay.metrics import evaluate  # noqa: E402
from eval.replay.outcome_contract import contract_version  # noqa: E402

FIXTURE = ROOT / "eval/replay/fixtures/nyc_dob_queens_nb/devvelocity_v0_known_then.nyc_queens_nb.jsonl"
THRESHOLDS = ROOT / "eval/replay/fixtures/thresholds.devvelocity-v0.json"
PROTOCOL = ROOT / "eval/replay/fixtures/dv_v0_evaluation_protocol.json"
OUT = ROOT / "eval" / "replay_results"

# Documented stable evaluation band (gap-free, under the 50k cap, pre-COVID).
BAND_START = (2001, 1)
BAND_END = (2019, 12)

BASELINE_PARAMS = {
    "sources": [{"source_id": "src-nyc-dob-queens-nb", "methodology_version": "permit-v1"}],
    "city": "Queens",
    "state": "NY",
    "attribute": "permit.issued_at",
    "period_days": 30,
    "baseline_periods": 6,
    "reporting_lag_days": 7,
    "minimum_baseline_records": 20,
}


def _band_cutoffs() -> list[datetime]:
    (ys, ms), (ye, me) = BAND_START, BAND_END
    cutoffs: list[datetime] = []
    y, m = ys, ms
    while (y, m) <= (ye, me):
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
        cutoffs = _band_cutoffs()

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
        fired = [s for s in run.signals if s.status == "fired"]
        print(f"observations          = {len(loaded.observation_ids)}")
        print(f"cutoffs               = {len(cutoffs)} monthly, {cutoffs[0].date()} .. {cutoffs[-1].date()}")
        print(f"run_fingerprint       = {run.run_fingerprint}")
        print(f"reproducible          = {run.run_fingerprint == repro.run_fingerprint}")
        print(f"status breakdown      = {dict(statuses)}")
        if scored:
            print(f"score min/median/max  = {scored[0]:.1f} / {scored[len(scored)//2]:.1f} / {scored[-1]:.1f}")
        print(f"signal_frequency      = {json.dumps(metrics['signal_frequency'])}")
        if fired:
            yrs = Counter(s.as_of.year for s in fired)
            print(f"fired                 = {len(fired)} ; by year = {dict(sorted(yrs.items()))}")

        # ── Predeclared-outcome scoring (sustained_elevated_activity) ──────────
        protocol = load_protocol(PROTOCOL)
        horizon = protocol["outcome_definition"]["value"]["horizon_windows_H"]
        data_end = corpus_end(db)
        outcomes = compute_sustained_outcomes(
            db, run, baseline_params=BASELINE_PARAMS,
            horizon_windows=horizon, data_end=data_end, contract_version=contract_version(protocol),
        )
        # Runtime projection so evaluate.py's scalar helpers can tally the boolean
        # outcome we already computed (the predeclared file is never edited). Drop
        # the nested structured rule so _outcome_spec falls through to the scalar
        # outcome_threshold/direction that matches our 1.0/0.0 encoding; every gate
        # value (sample floors, tolerance, P0.8 preconditions) is left intact.
        metrics_protocol = {
            k: v for k, v in protocol.items() if k not in ("outcome", "outcome_definition")
        }
        metrics_protocol.update(METRICS_OUTCOME_PROJECTION)
        outcome_eval = evaluate_outcomes(
            run, outcomes=outcomes, protocol=metrics_protocol, baseline=baseline,
        )
        fired_positive = sum(
            1 for s in fired if outcomes.get(s.as_of.replace(microsecond=0).isoformat()) == 1.0
        )
        fired_evaluable = sum(1 for s in fired if s.as_of.replace(microsecond=0).isoformat() in outcomes)
        fpr = outcome_eval["false_positive_rate"]
        hr = outcome_eval["hit_rate"]
        print("\n── legacy implementation reproduction: sustained_elevated_activity (H=%d x 30d) ──" % horizon)
        print("Protocol window contradiction remains historical; not a v2 evaluation or validation.")
        print(f"evaluable outcomes    = {len(outcomes)} (fired evaluable = {fired_evaluable})")
        print(f"fired & sustained     = {fired_positive} / {fired_evaluable}")
        print(f"false_discovery_share = {fpr['false_positive_rate']} "
              f"(fp={fpr['false_positives']}/n={fpr['n']}, tolerance={fpr['tolerance']})")
        print(f"hit_rate              = {hr['hit_rate']} (hits={hr['hits']}/n={hr['n']})")
        print(f"VERDICT               = {outcome_eval['verdict']['verdict']}")
        print(f"  reason              = {outcome_eval['verdict']['reason']}")

        OUT.mkdir(parents=True, exist_ok=True)
        out_dir = OUT / manifest.run_id
        out_dir.mkdir(parents=True, exist_ok=False)  # Never overwrite historical research artifacts.
        (out_dir / "manifest.json").write_text(json.dumps(manifest.to_json(), sort_keys=True, indent=2))
        (out_dir / "metrics.json").write_text(json.dumps(metrics, sort_keys=True, indent=2))
        (out_dir / "outcome_evaluation.json").write_text(json.dumps(outcome_eval, sort_keys=True, indent=2, default=str))
        (out_dir / "outcomes.json").write_text(json.dumps(outcomes, sort_keys=True, indent=2))
        with (out_dir / "signals.jsonl").open("w") as handle:
            for signal in run.signals:
                handle.write(json.dumps(signal.canonical(), sort_keys=True) + "\n")
        print(f"Wrote {out_dir}/manifest.json, metrics.json, signals.jsonl")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
