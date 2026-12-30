"""Observed activity outcomes with explicit, separately versioned semantics.

The original protocol is internally contradictory (k=1..H versus its T_eval).
The default LEGACY_VERSION preserves the historical implementation solely for
reproduction; it is not proof that old runs complied with that protocol. V2 is
opt-in, requires UTC-midnight cutoffs, and implements the new explicit contract.
Neither extractor authenticates source coverage or validates investment outcomes.
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta
from typing import Any, Mapping

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.temporal import TemporalObservation
from app.schemas.activity_baseline import ActivityBaselineRequest
from app.services.activity_baseline import activity_baseline
from app.services.temporal_service import utc
from eval.replay.outcome_contract import LEGACY_VERSION, V2_VERSION, v2_window_bounds

# Encoding of the boolean predeclared outcome for evaluate.py's scalar helpers.
OUTCOME_POSITIVE = 1.0
OUTCOME_NEGATIVE = 0.0
METRICS_OUTCOME_PROJECTION = {"outcome_threshold": 1, "outcome_direction": "gte"}

_DECIDABLE = ("fired", "no_signal")


def corpus_end(db: Session, *, org_id: str = "default-org") -> datetime:
    """Latest effective date present in the loaded cohort (the end of observed data)."""
    value = db.execute(
        select(func.max(TemporalObservation.effective_at)).where(
            TemporalObservation.organization_id == org_id,
        )
    ).scalar_one()
    return utc(value)


def _legacy_outcomes(
    db,
    run,
    *,
    baseline_params: Mapping[str, Any],
    horizon_windows: int,
    data_end: datetime,
) -> dict[str, float]:
    """Return {cutoff_iso: 1.0|0.0} for every EVALUABLE decidable cutoff.

    Only fired/no_signal cutoffs are decidable (unavailable/insufficient_history
    are skipped). A cutoff is evaluable only when all H post-T windows end at or
    before ``data_end``; otherwise it is omitted (``not_yet_evaluable``) and never
    enters any denominator.
    """
    lag = int(baseline_params["reporting_lag_days"])
    # The outcome window IS the baseline window; deriving it from baseline_params
    # keeps the post-T windows aligned with the signal's own counting windows
    # (a separate default would silently diverge when period_days != 30).
    window_days = int(baseline_params["period_days"])
    base = {k: v for k, v in baseline_params.items()}
    outcomes: dict[str, float] = {}

    for signal in run.signals:
        if signal.status not in _DECIDABLE:
            continue
        T = utc(signal.as_of)
        post_as_of = T + timedelta(days=horizon_windows * window_days + lag)
        # post call's current-window end = day(T) + H*window_days; require it observed.
        post_end = T.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=horizon_windows * window_days)
        if post_end > data_end:
            continue  # not_yet_evaluable: horizon not fully observed

        at_T = activity_baseline(db, ActivityBaselineRequest(as_of=T, **base))
        if not at_T["sources"]:
            continue
        mean_T = at_T["sources"][0]["baseline_mean_observed_records"]

        post = activity_baseline(db, ActivityBaselineRequest(as_of=post_as_of, **base))
        if post["status"] == "bounded_query_exceeded" or not post["sources"]:
            continue
        post_windows = post["sources"][0]["windows"][-horizon_windows:]
        if len(post_windows) < horizon_windows:
            continue
        sustained = all(w["observed_records"] >= mean_T for w in post_windows)
        outcomes[utc(signal.as_of).isoformat()] = OUTCOME_POSITIVE if sustained else OUTCOME_NEGATIVE

    return outcomes


def compute_sustained_outcomes(
    db, run, *, baseline_params: Mapping[str, Any], horizon_windows: int,
    data_end: datetime, contract_version: str = LEGACY_VERSION,
) -> dict[str, float]:
    """Dispatch explicitly; the default retains historical legacy arithmetic.

    New evaluations must pass the version obtained from outcome_contract's
    validated v2 protocol. Missing/ambiguous v2 reader evidence stays omitted.
    The returned map alone is not a corpus qualification or validation receipt.
    """
    if contract_version == LEGACY_VERSION:
        return _legacy_outcomes(db, run, baseline_params=baseline_params,
                                horizon_windows=horizon_windows, data_end=data_end)
    if contract_version != V2_VERSION:
        raise ValueError("Unsupported outcome contract version")
    return _v2_outcomes(db, run, baseline_params=baseline_params,
                        horizon_windows=horizon_windows, data_end=data_end)


def _v2_outcomes(db, run, *, baseline_params, horizon_windows, data_end):
    if not isinstance(data_end, datetime) or data_end.tzinfo is None:
        raise ValueError("Outcome data end must be timezone-aware")
    base = dict(baseline_params)
    if type(base.get("sources")) is not list or len(base["sources"]) != 1:
        raise ValueError("V2 requires exactly one pinned source")
    source_id = base["sources"][0]["source_id"]
    method = base["sources"][0]["methodology_version"]
    outcomes = {}
    for signal in run.signals:
        if signal.status not in _DECIDABLE or signal.mode != "known_then":
            continue
        windows, evaluation_as_of = v2_window_bounds(
            signal.as_of, period_days=base["period_days"], horizon_windows=horizon_windows,
            reporting_lag_days=base["reporting_lag_days"],
        )
        if windows[-1][1] > utc(data_end):
            continue
        at_cutoff = activity_baseline(db, ActivityBaselineRequest(as_of=signal.as_of, **base))
        source = _single_source(at_cutoff, source_id, method)
        if source is None or source["status"] != "needs_coverage_review":
            continue
        mean = source["baseline_mean_observed_records"]
        if type(mean) not in (int, float) or not math.isfinite(mean) or mean <= 0:
            continue
        post = activity_baseline(db, ActivityBaselineRequest(as_of=evaluation_as_of, **base))
        future = _single_source(post, source_id, method)
        if future is None or future["status"] == "ambiguous_latest_observation":
            continue
        observed = future["windows"][-horizon_windows:]
        if len(observed) != len(windows):
            continue
        for row, (start, end) in zip(observed, windows):
            if utc(row["start"]) != start or utc(row["end"]) != end:
                raise ValueError("Reader window boundaries differ from v2 contract")
            if type(row["observed_records"]) is not int or row["observed_records"] < 0:
                raise ValueError("Invalid observed activity count")
        outcomes[utc(signal.as_of).isoformat()] = (
            OUTCOME_POSITIVE if all(row["observed_records"] >= mean for row in observed)
            else OUTCOME_NEGATIVE
        )
    return outcomes


def _single_source(report, source_id, method):
    if report["status"] == "bounded_query_exceeded" or len(report["sources"]) != 1:
        return None
    source = report["sources"][0]
    if source["source_id"] != source_id or source["methodology_version"] != method:
        raise ValueError("Reader source differs from pinned v2 cohort")
    return source
