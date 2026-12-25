"""The cutoff-safe sustained_elevated_activity extractor (eval/replay/dv_outcomes)."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from eval.replay.driver import CutoffSignal
from eval.replay.dv_outcomes import compute_sustained_outcomes, corpus_end
from tests.test_activity_baseline import _cohort_factory


@pytest.fixture
def cohort(db, monkeypatch):
    return _cohort_factory(db, monkeypatch)


# Noon matches the cohort fixture's default recorded_at (AS_OF - 1h), so the
# records are actually known as-of T; activity_baseline floors to the day for
# window math regardless.
T = datetime(2026, 6, 1, 12, tzinfo=timezone.utc)

BASE = dict(
    city="Columbus", state="OH", attribute="permit.filed_at",
    period_days=7, baseline_periods=6, reporting_lag_days=0, minimum_baseline_records=1,
)


def _run(*as_ofs):
    signals = tuple(
        CutoffSignal(as_of=a, status="fired", value=100.0, drivers=[], fingerprint="f", mode="known_then")
        for a in as_ofs
    )
    return SimpleNamespace(signals=signals)


def _params(source):
    return dict(sources=[{"source_id": source.id, "methodology_version": "test-v1"}], **BASE)


def test_sustained_is_positive_and_revert_is_negative(db, cohort):
    source, add = cohort()
    # Baseline: one record in each of the six 7-day windows before T's current window.
    for w in range(1, 7):
        add(f"base-{w}", T - timedelta(days=7 * w + 1))   # mean_T = 6/6 = 1.0
    # Three post-T windows [T,T+7),[T+7,T+14),[T+14,T+21): all populated -> sustained.
    for k, day in enumerate([1, 8, 15]):
        add(f"post-{k}", T + timedelta(days=day))
    # A later record so the horizon T+21 is fully observed (data_end beyond it).
    add("future-marker", T + timedelta(days=60))

    outcomes = compute_sustained_outcomes(
        db, _run(T), baseline_params=_params(source), horizon_windows=3, data_end=corpus_end(db),
    )
    assert outcomes[T.isoformat()] == 1.0

    # Now make the middle post window empty -> reverted (count 0 < mean 1.0).
    source2, add2 = cohort()
    for w in range(1, 7):
        add2(f"b-{w}", T - timedelta(days=7 * w + 1))
    add2("p0", T + timedelta(days=1))
    add2("p2", T + timedelta(days=15))            # middle window [T+7,T+14) left empty
    add2("future-marker", T + timedelta(days=60))
    outcomes2 = compute_sustained_outcomes(
        db, _run(T), baseline_params=_params(source2), horizon_windows=3, data_end=corpus_end(db),
    )
    assert outcomes2[T.isoformat()] == 0.0


def test_unobserved_horizon_is_omitted(db, cohort):
    source, add = cohort()
    for w in range(1, 7):
        add(f"base-{w}", T - timedelta(days=7 * w + 1))
    for k, day in enumerate([1, 8, 15]):
        add(f"post-{k}", T + timedelta(days=day))
    # No record beyond T+21, so data_end < horizon end -> not_yet_evaluable.
    outcomes = compute_sustained_outcomes(
        db, _run(T), baseline_params=_params(source), horizon_windows=3, data_end=corpus_end(db),
    )
    assert T.isoformat() not in outcomes
