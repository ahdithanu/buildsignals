"""Cutoff-safe extractor for the predeclared ``sustained_elevated_activity`` outcome.

``eval/replay/evaluate.py`` scores hit-rate / false-positive-rate from an
``outcomes`` map (cutoff -> realized outcome) that the CALLER computes from
post-cutoff data; it deliberately treats the protocol's structured outcome rule
as undecidable until an extractor exists. This is that extractor for
Development Velocity v0.

The predeclared rule (fixtures/dv_v0_evaluation_protocol.json):

    For a signal at cutoff T, the outcome is POSITIVE iff the observed per-window
    permit count for the same pinned source/attribute is >= the trailing baseline
    mean computed as-of T, in EACH of the next H consecutive 30-day windows that
    fall strictly after T's current window. Read ONLY through activity_baseline()
    at as_of = T_eval = T + H*30 + reporting_lag_days (so only information that
    became available strictly after T is used, and a later correction dated after
    T_eval cannot leak in). A signal is EVALUABLE only if all H post-T windows end
    at or before the end of the qualified corpus.

Implementation notes (all reads go through the hardened, cutoff-safe
``activity_baseline``; no wall clock, no writes):

- baseline_mean_at_T = ``activity_baseline(as_of=T).sources[0].baseline_mean_observed_records``.
- The H post-T windows are the LAST H windows of ``activity_baseline`` called at
  ``as_of = T + H*30d + lag``: that call's windows end at day(T)+H*30, so its
  final H windows are exactly [T,T+30), [T+30,T+60), ... [T+(H-1)*30, T+H*30) —
  the H consecutive windows strictly after T's current window, each read with the
  latest interpretation known as-of T_eval.
- The outcome is encoded as 1.0 (POSITIVE / sustained) or 0.0 (NEGATIVE /
  reverted) so evaluate.py's scalar helpers can tally it with
  ``outcome_threshold=1, outcome_direction='gte'`` (a runtime projection — the
  predeclared file is never edited).
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Mapping

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.temporal import TemporalObservation
from app.schemas.activity_baseline import ActivityBaselineRequest
from app.services.activity_baseline import activity_baseline
from app.services.temporal_service import utc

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


def compute_sustained_outcomes(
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
