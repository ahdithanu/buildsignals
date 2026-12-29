"""EXPLORATORY threshold sweep for Development Velocity v0 on the NYC Queens set.

NOT a protocol change and NOT a threshold re-selection. The predeclared, hashed
firing threshold (score >= 70) in fixtures/thresholds.devvelocity-v0.json and
fixtures/dv_v0_evaluation_protocol.json is unchanged and stays the only threshold
any validation claim may ever use. This script only characterises how the signal's
false-discovery/reversion share and firing frequency would vary across candidate thresholds,
to inform future work — it is reported as analysis, never retrofit into the
predeclared protocol (doing so would be post-hoc tuning, which the protocol and
the run_fingerprint/thresholds_id binding exist to forbid and make detectable).

The sustained_elevated_activity outcome is a property of each cutoff (did activity
persist for H windows after T), computed once via the cutoff-safe extractor and
independent of any threshold; a candidate threshold only selects which scored
cutoffs count as "fired". So the sweep is pure post-processing of the
(score, outcome) pairs the real run already produced.

    python -m eval.replay.dv_threshold_sweep
"""
from __future__ import annotations

import sys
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
from eval.replay.driver import replay  # noqa: E402
from eval.replay.dv_outcomes import compute_sustained_outcomes, corpus_end  # noqa: E402
from eval.replay.evaluate import load_protocol  # noqa: E402
from eval.replay.manifest import freeze, load_fixture, load_thresholds  # noqa: E402
from eval.replay.nyc_queens_nb_run import (  # noqa: E402
    BASELINE_PARAMS,
    FIXTURE,
    PROTOCOL,
    THRESHOLDS,
    _band_cutoffs,
)
from eval.replay.outcome_contract import contract_version  # noqa: E402

# The one threshold the protocol predeclared; marked in the table, never moved.
PREDECLARED_THRESHOLD = 70
CANDIDATES = list(range(50, 100, 5))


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
        protocol = load_protocol(PROTOCOL)
        horizon = protocol["outcome_definition"]["value"]["horizon_windows_H"]
        min_fired = protocol["min_fired_signals"]
        fp_tol = protocol["false_positive_tolerance"]["value"]
        outcomes = compute_sustained_outcomes(
            db, run, baseline_params=BASELINE_PARAMS,
            horizon_windows=horizon, data_end=corpus_end(db), contract_version=contract_version(protocol),
        )

        # (score, outcome-or-None) per scored cutoff. Outcome is threshold-independent.
        scored = []
        for sig in run.signals:
            if sig.value is None:
                continue
            key = sig.as_of.replace(microsecond=0).isoformat()
            scored.append((sig.value, outcomes.get(key)))
        eligible = len(scored)

        print(f"eligible scored cutoffs = {eligible}; predeclared threshold = {PREDECLARED_THRESHOLD}; "
              f"legacy false-discovery tolerance = {fp_tol}; min_fired = {min_fired}")
        print(f"{'thr':>4} {'fired':>6} {'freq':>6} {'eval':>5} {'revert':>6} {'fd_share':>8} "
              f"{'hit':>6} {'>=min':>6} {'<=tol':>6}")
        for thr in CANDIDATES:
            fired = [(s, o) for s, o in scored if s >= thr]
            evaluable = [o for s, o in fired if o is not None]
            n_eval = len(evaluable)
            reverts = sum(1 for o in evaluable if o == 0.0)
            fpr = (reverts / n_eval) if n_eval else None
            hit = (1 - fpr) if fpr is not None else None
            freq = len(fired) / eligible if eligible else 0.0
            meets_floor = len(fired) >= min_fired
            meets_tol = (fpr is not None and fpr <= fp_tol)
            mark = "  <= predeclared" if thr == PREDECLARED_THRESHOLD else ""
            fpr_s = f"{fpr:.3f}" if fpr is not None else "  -  "
            hit_s = f"{hit:.3f}" if hit is not None else "  -  "
            print(f"{thr:>4} {len(fired):>6} {freq:>6.3f} {n_eval:>5} {reverts:>6} {fpr_s:>8} "
                  f"{hit_s:>6} {str(meets_floor):>6} {str(meets_tol):>6}{mark}")

        print("\nNOTE: exploratory only. The predeclared threshold stays 70; no value "
              "below is adopted. A threshold chosen here after seeing these results "
              "would be post-hoc tuning and is explicitly out of scope.")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
