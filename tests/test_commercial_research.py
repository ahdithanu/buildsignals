from datetime import datetime, timezone

import pytest

from eval.commercial_expansion import qualify


def run(**changes):
    args = dict(
        prediction_at=datetime(2020, 1, 31, tzinfo=timezone.utc),
        outcome_as_of=datetime(2021, 1, 31, tzinfo=timezone.utc),
        event_observations=[datetime(2020, 2, 1, tzinfo=timezone.utc)],
        horizon_months=12,
        snapshot_id="synthetic-frozen-1",
        controls_available=False,
    )
    return qualify(**dict(args, **changes))


def test_late_capture_is_not_a_known_then_event():
    result = run()
    assert result["eligible_events"] == 0
    assert result["excluded_future_observations"] == 1
    assert result["status"] == "insufficient_coverage"


@pytest.mark.parametrize("horizon", [36, 60])
def test_immature_outcomes_block_long_horizons(horizon):
    assert "mature_outcomes" in run(horizon_months=horizon)["missing_inputs"]


def test_eligible_data_does_not_prove_predictive_or_causal_value():
    result = run(
        event_observations=[datetime(2020, 1, 1, tzinfo=timezone.utc)], controls_available=True
    )
    assert result["status"] == "eligible_for_research_review"
    assert result["predictive_validity"] == "unvalidated"
    assert result["causal_claim"] is False


def test_naive_dates_and_unsupported_horizons_refuse():
    with pytest.raises(ValueError):
        run(prediction_at=datetime(2020, 1, 1))
    with pytest.raises(ValueError):
        run(horizon_months=6)


def test_truthy_strings_cannot_establish_control_qualification():
    with pytest.raises(ValueError):
        run(controls_available="false")
