"""Synthetic temporal/metric contract checks; not a historical validation run."""
import hashlib
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from eval.replay.driver import CutoffSignal
from eval.replay.dv_outcomes import compute_sustained_outcomes
from eval.replay.evaluate import (
    conventional_false_positive_rate,
    false_discovery_rate,
    false_positive_rate,
    load_protocol,
)
from eval.replay.outcome_contract import (
    LEGACY_VERSION,
    V2_VERSION,
    contract_version,
    v2_window_bounds,
)
from tests.test_activity_baseline import _cohort_factory

FIXTURES = Path(__file__).resolve().parents[1] / "eval/replay/fixtures"
T = datetime(2026, 6, 2, tzinfo=timezone.utc)
BASE = dict(city="Columbus", state="OH", attribute="permit.filed_at", period_days=30,
            baseline_periods=6, reporting_lag_days=7, minimum_baseline_records=1)


def signal(at=T, status="fired", mode="known_then"):
    return CutoffSignal(as_of=at, status=status, value=100, drivers=[], fingerprint="synthetic", mode=mode)


def protocol():
    return load_protocol(FIXTURES / "dv_v0_evaluation_protocol_v2.json")


def bounds(**changes):
    return v2_window_bounds(T, **{**dict(period_days=30, horizon_windows=3, reporting_lag_days=7), **changes})


def test_original_protocol_is_preserved_and_v2_is_not_claimed_predeclared():
    old = (FIXTURES / "dv_v0_evaluation_protocol.json").read_bytes()
    new = protocol()
    assert hashlib.sha256(old).hexdigest() == new["original_protocol_sha256"]
    assert "predeclared_on" not in new
    assert new["status"] == "versioned_clarification_not_original_predeclaration"
    assert contract_version(load_protocol(FIXTURES / "dv_v0_evaluation_protocol.json")) == LEGACY_VERSION
    assert contract_version(new) == V2_VERSION
    assert new["false_discovery_tolerance"] == new["false_positive_tolerance"]["value"] == .33


def test_v2_exact_half_open_windows_and_lag_knowledge_cutoff():
    windows, as_of = bounds()
    assert windows == [(T + timedelta(days=k * 30), T + timedelta(days=(k + 1) * 30)) for k in range(3)]
    assert as_of == T + timedelta(days=97)
    assert windows[0][0] == T and windows[-1][1] == T + timedelta(days=90)


@pytest.mark.parametrize("changes", [dict(period_days=True), dict(period_days=7),
                                     dict(horizon_windows=3.0), dict(horizon_windows=2),
                                     dict(reporting_lag_days=True), dict(reporting_lag_days=-1)])
def test_v2_rejects_parameter_drift_and_bool_aliases(changes):
    with pytest.raises(ValueError):
        bounds(**changes)


@pytest.mark.parametrize("cutoff", [T.replace(tzinfo=None), T + timedelta(microseconds=1), T + timedelta(hours=12)])
def test_v2_refuses_silent_cutoff_flooring(cutoff):
    with pytest.raises(ValueError):
        v2_window_bounds(cutoff, period_days=30, horizon_windows=3, reporting_lag_days=7)


@pytest.mark.parametrize("change", [lambda p: p["outcome_contract"].update(version="unknown"),
                                    lambda p: p["outcome_contract"].update(first_window_offset=False),
                                    lambda p: p.update(false_discovery_tolerance=.2),
                                    lambda p: p["outcome_definition"]["value"].update(horizon_windows_H=4),
                                    lambda p: p["outcome_definition"]["value"].update(window_days=30.0),
                                    lambda p: p["horizon_days"].update(value=180),
                                    lambda p: p["horizon_days"].update(value=90.0),
                                    lambda p: p["outcome_definition"]["value"].update(outcome_window="k=1..H")])
def test_versioned_protocol_refuses_contradiction(change):
    value = deepcopy(protocol())
    change(value)
    with pytest.raises(ValueError):
        contract_version(value)


def seeded(db, monkeypatch):
    source, add = _cohort_factory(db, monkeypatch)()
    for k in range(1, 7):
        add(f"baseline-{k}", T - timedelta(days=k * 30 + 8),
            recorded=T - timedelta(days=1), received=T - timedelta(days=1))
    return source, add


def outcomes(db, source, **changes):
    values = dict(baseline_params={"sources": [{"source_id": source.id, "methodology_version": "test-v1"}], **BASE},
                  horizon_windows=3, data_end=T + timedelta(days=90), contract_version=V2_VERSION)
    values.update(changes)
    return compute_sustained_outcomes(db, SimpleNamespace(signals=[signal()]), **values)


def test_actual_reader_start_boundaries_are_included_and_end_is_excluded(db, monkeypatch):
    source, add = seeded(db, monkeypatch)
    for day in (0, 30, 60):
        add(f"post-{day}", T + timedelta(days=day), recorded=T + timedelta(days=day, hours=1), received=T + timedelta(days=day))
    add("at-final-end", T + timedelta(days=90), recorded=T + timedelta(days=91), received=T + timedelta(days=90))
    assert outcomes(db, source) == {T.isoformat(): 1.0}


def test_actual_reader_only_end_boundary_cannot_fill_missing_final_window(db, monkeypatch):
    source, add = seeded(db, monkeypatch)
    for day in (0, 30, 90):
        add(f"post-{day}", T + timedelta(days=day), recorded=T + timedelta(days=day, hours=1), received=T + timedelta(days=day))
    assert outcomes(db, source) == {T.isoformat(): 0.0}


def test_horizon_one_microsecond_short_is_missing_not_negative(db, monkeypatch):
    source, _ = seeded(db, monkeypatch)
    assert outcomes(db, source, data_end=T + timedelta(days=90) - timedelta(microseconds=1)) == {}


@pytest.mark.parametrize("late_seconds,expected", [(1, 1.0), (-1, 0.0)])
def test_outcome_knowledge_cutoff_excludes_later_correction(db, monkeypatch, late_seconds, expected):
    source, add = seeded(db, monkeypatch)
    for day in (0, 30, 60):
        add(f"post-{day}", T + timedelta(days=day), recorded=T + timedelta(days=day, hours=1), received=T + timedelta(days=day))
    add("post-30", effective=None, recorded=T + timedelta(days=97, seconds=late_seconds),
        received=T + timedelta(days=97, seconds=late_seconds))
    assert outcomes(db, source) == {T.isoformat(): expected}


def test_unavailable_reader_and_reconstructed_signal_do_not_create_negative(db, monkeypatch):
    source, _ = seeded(db, monkeypatch)
    monkeypatch.setattr("eval.replay.dv_outcomes.activity_baseline", lambda *_args, **_kwargs: {"status": "bounded_query_exceeded", "sources": []})
    assert outcomes(db, source) == {}
    run = SimpleNamespace(signals=[signal(mode="reconstructed")])
    params = {"sources": [{"source_id": source.id, "methodology_version": "test-v1"}], **BASE}
    monkeypatch.setattr("eval.replay.dv_outcomes.activity_baseline", lambda *_args, **_kwargs: pytest.fail("reconstructed signal reader called"))
    assert compute_sustained_outcomes(db, run, baseline_params=params, horizon_windows=3,
                                     data_end=T, contract_version=V2_VERSION) == {}


def test_false_discovery_and_conventional_fpr_have_different_denominators():
    signals = [signal(T + timedelta(days=i), status="fired" if i < 2 else "no_signal") for i in range(5)]
    realized = {signals[0].as_of: 1, signals[1].as_of: 0, signals[2].as_of: 0, signals[3].as_of: 0}
    p = {"outcome_threshold": 1, "false_positive_tolerance": .33}
    legacy = false_positive_rate(signals, outcomes=realized, protocol=p)
    canonical = false_discovery_rate(signals, outcomes=realized, protocol=p)
    conventional = conventional_false_positive_rate(signals, outcomes=realized, protocol=p)
    assert legacy["false_positive_rate"] == canonical["false_discovery_rate"] == .5
    assert canonical["numerator"] == 1 and canonical["denominator"] == 2
    assert conventional["conventional_false_positive_rate"] == 1 / 3
    assert conventional["denominator"] == 3 and conventional["acceptance_tolerance"] is None
    assert legacy["tolerance"] == .33


def test_no_negative_outcomes_does_not_invent_conventional_fpr():
    result = conventional_false_positive_rate([signal()], outcomes={T: 1}, protocol={"outcome_threshold": 1})
    assert result["denominator"] == 0 and result["conventional_false_positive_rate"] is None


def test_new_contract_and_extractor_bytes_are_pinned_in_replay_manifests():
    from eval.replay.manifest import _module_hashes
    hashes = _module_hashes()
    for name in ("dv_outcomes.py", "outcome_contract.py"):
        assert hashes[name] == hashlib.sha256((FIXTURES.parent / name).read_bytes()).hexdigest()


@pytest.mark.parametrize("metric", [false_positive_rate, false_discovery_rate, conventional_false_positive_rate])
def test_unsupported_knowledge_mode_is_not_called_known_then(metric):
    with pytest.raises(ValueError, match="knowledge mode"):
        metric([signal(mode="unsupported")], outcomes={T: 0}, protocol={"outcome_threshold": 1})
