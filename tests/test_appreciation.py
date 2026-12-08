"""The appreciation layer is a backtest GATE, not a forecast. These tests pin
that it withholds any projection until the signal shows out-of-sample skill, and
that the packaged single-vintage reference can never clear that gate."""
from app.services import appreciation as appr
from app.services import investment_areas as areas


def test_rank_correlation_is_monotonic_and_none_without_variation():
    rising = [(i, i * 2.0) for i in range(10)]
    falling = [(i, -i * 2.0) for i in range(10)]
    assert round(appr.rank_correlation(rising), 6) == 1.0
    assert round(appr.rank_correlation(falling), 6) == -1.0
    assert appr.rank_correlation([(1, 5), (2, 5), (3, 5)]) is None   # no y variation
    assert appr.rank_correlation([(1, 2)]) is None                   # too few points


def test_backtest_insufficient_with_too_few_observations():
    obs = [{"signal": i / 10, "realized_return": i / 100, "horizon_years": 2}
           for i in range(10)]            # below MIN_OBSERVATIONS_PER_HORIZON
    report = appr.backtest(obs)
    assert report["status"] == "insufficient_history"
    assert report["observation_count"] == 10
    assert report["horizons"][0]["calibrated"] is False


def test_backtest_calibrated_only_with_skillful_out_of_sample_signal():
    # 40 metros where realized forward return tracks the as-of signal.
    skillful = [{"signal": i / 40, "realized_return": i / 40 * 0.1 + (i % 3) * 0.001,
                 "horizon_years": 2} for i in range(40)]
    report = appr.backtest(skillful)
    assert report["status"] == "calibrated"
    horizon = report["horizons"][0]
    assert horizon["observations"] == 40
    assert horizon["rank_correlation"] >= appr.MIN_RANK_CORRELATION
    assert horizon["tercile_lift"] > 0

    # Same count, but the signal is pure noise versus realized return.
    noise = [{"signal": (i * 7) % 40, "realized_return": (i * 13) % 40 * -0.01,
              "horizon_years": 2} for i in range(40)]
    assert appr.backtest(noise)["status"] == "insufficient_history"


def test_observations_need_three_vintages_for_disjoint_windows():
    # Two HPI vintages (the momentum pair) yield no out-of-sample observation.
    single_pair = {"metros": [{"hpi": {2023: 100.0, 2025: 110.0}}]}
    assert appr.observations_from_snapshot(single_pair) == []

    # Three vintages yield one disjoint (signal, realized) observation per metro.
    three = {"metros": [{"hpi": {2021: 100.0, 2023: 110.0, 2025: 121.0}}]}
    obs = appr.observations_from_snapshot(three)
    assert len(obs) == 1
    assert round(obs[0]["signal"], 4) == 0.1 and round(obs[0]["realized_return"], 4) == 0.1
    assert obs[0]["horizon_years"] == 2


def test_observations_tile_non_overlapping_return_windows():
    # A 2-year vintage ladder. Non-overlapping tiling steps by two vintages so no
    # return interval is reused: (2015,17,19) then (2019,21,23) share only the
    # 2019 price level, never a return window. 2025 has no later vintage to close
    # a window and is left unused rather than overlapped.
    ladder = {2015: 100.0, 2017: 110.0, 2019: 121.0,
              2021: 133.1, 2023: 146.41, 2025: 161.051}
    obs = appr.observations_from_snapshot({"metros": [{"hpi": ladder}]})
    assert len(obs) == 2
    assert all(o["horizon_years"] == 2 for o in obs)
    # Both windows are the same 10% compounding, measured at distinct as-of dates.
    assert {round(o["signal"], 4) for o in obs} == {0.1}
    assert {round(o["realized_return"], 4) for o in obs} == {0.1}


def _skillful_history(n=60):
    # n metros whose realized forward return increases monotonically with the
    # as-of signal: v1/base-1 == v2/v1-1 == i/300, so rank correlation is perfect.
    metros = []
    for i in range(n):
        base = 100.0
        v1 = base * (1 + i / 300)
        v2 = v1 * (1 + i / 300)
        metros.append({"hpi": {2019: base, 2021: v1, 2023: v2}})
    return {"metros": metros}


def test_history_panel_clears_the_gate_only_with_out_of_sample_skill():
    report = appr.backtest(appr.observations_from_snapshot(_skillful_history(60)))
    assert report["observation_count"] == 60          # one disjoint window per metro
    assert report["status"] == "calibrated"
    assert report["horizons"][0]["horizon_years"] == 2
    assert report["horizons"][0]["rank_correlation"] >= appr.MIN_RANK_CORRELATION

    # Same panel size, but signal and realized are unrelated -> gate stays shut.
    noise = {"metros": [{"hpi": {2019: 100.0, 2021: 100.0 + (i * 7) % 40,
                                 2023: 100.0 + (i * 13) % 40}} for i in range(60)]}
    assert appr.backtest(appr.observations_from_snapshot(noise))["status"] == "insufficient_history"


def test_appreciation_service_uses_history_panel_and_still_withholds_forecast(monkeypatch):
    from app import config
    from app.services import investment_areas as areas

    monkeypatch.setattr(config, "APPRECIATION_OUTLOOK_ENABLED", True)
    # target_signal=None exercises the no-band path (no comparable-momentum metro).
    out = areas.appreciation(None, "12060", history=_skillful_history(60), target_signal=None)
    assert out["calibration"]["status"] == "calibrated"   # the gate has cleared
    assert out["status"] == "research"
    assert "band" not in out
    assert out["projection"]["status"] == "research_preview"  # no point forecast served


def _multi_cohort_history(n=60):
    # Vintages 2015..2023 tile (non-overlapping) into two as-of cohorts, 2017 and
    # 2021; realized forward return tracks the as-of signal, so each cohort is
    # individually skillful.
    metros = []
    for i in range(n):
        g = 1 + i / 300
        levels = [100.0]
        for _ in range(4):
            levels.append(levels[-1] * g)
        metros.append({"hpi": dict(zip((2015, 2017, 2019, 2021, 2023), levels))})
    return {"metros": metros}


def _recent_unstable_history(n=60):
    # Two as-of cohorts: 2017 is skillful (signal == realized == i/300) but the
    # most recent 2021 cohort is noise (realized is scrambled vs its signal). The
    # pooled correlation still clears the bar, carried by the 2017 half.
    metros = []
    for i in range(n):
        g = 1 + i / 300
        l15 = 100.0
        l17 = l15 * g
        l19 = l17 * g                         # 2017 cohort: perfectly skillful
        l21 = l19 * (1 + i / 300)             # 2021 signal rises with i
        l23 = l21 * (1 + ((i * 7) % n) / 300)  # 2021 realized unrelated to signal
        metros.append({"hpi": dict(zip((2015, 2017, 2019, 2021, 2023), [l15, l17, l19, l21, l23]))})
    return {"metros": metros}


def test_observations_carry_their_as_of_year():
    obs = appr.observations_from_snapshot({"metros": [{"hpi": {2019: 100.0, 2021: 110.0, 2023: 121.0}}]})
    assert obs[0]["as_of"] == 2021  # the t1 the signal is known as-of


def test_cohort_rank_correlations_are_reported_per_as_of_year():
    cohorts = appr.cohort_rank_correlations(appr.observations_from_snapshot(_multi_cohort_history(60)))
    assert [c["as_of"] for c in cohorts] == [2017, 2021]
    assert all(c["observations"] == 60 for c in cohorts)
    assert all(c["rank_correlation"] >= appr.MIN_RANK_CORRELATION for c in cohorts)


def test_signal_band_returns_a_realized_distribution_not_a_point_forecast():
    obs = appr.observations_from_snapshot(_skillful_history(60))  # signal == realized == i/300
    high = appr.signal_band(obs, target_signal=59 / 300)
    assert high is not None and high["observations"] >= 10
    dist = high["realized_return_distribution"]
    assert dist["p10"] <= dist["median"] <= dist["p90"]
    assert "predicted_return" not in high and "point_estimate" not in high
    # A low-momentum target lands in a lower band with a lower realized median.
    low = appr.signal_band(obs, target_signal=1 / 300)
    assert low["realized_return_distribution"]["median"] < dist["median"]


def test_cohort_stability_requires_multiple_cohorts_and_a_skillful_recent_one():
    stable = appr.cohort_stability(appr.observations_from_snapshot(_multi_cohort_history(60)))
    assert stable["stable"] is True and stable["reason"] is None
    assert stable["measurable_cohorts"] == 2 and stable["passing_cohorts"] == 2
    assert stable["most_recent"]["as_of"] == 2021

    # A single skillful cohort cannot evidence stability across regimes.
    one = appr.cohort_stability(appr.observations_from_snapshot(_skillful_history(60)))
    assert one["stable"] is False and "at least 2" in one["reason"]


def test_cohort_stability_fails_when_the_most_recent_cohort_is_weak():
    stab = appr.cohort_stability(appr.observations_from_snapshot(_recent_unstable_history(60)))
    assert stab["stable"] is False
    assert stab["most_recent"]["as_of"] == 2021
    assert "most recent cohort (2021)" in stab["reason"]


def test_appreciation_outlook_adds_band_only_when_skill_is_stable_across_cohorts():
    hist = _multi_cohort_history(60)
    without = appr.appreciation_outlook(hist, "12060")
    assert without["status"] == "research" and "band" not in without
    assert without["stability"]["stable"] is True
    assert [c["as_of"] for c in without["cohorts"]] == [2017, 2021]
    with_target = appr.appreciation_outlook(hist, "12060", target_signal=59 / 300)
    assert with_target["band"]["realized_return_distribution"]["median"] is not None


def test_appreciation_outlook_withholds_band_when_skill_is_unstable():
    out = appr.appreciation_outlook(_recent_unstable_history(60), "12060", target_signal=59 / 300)
    assert out["status"] == "research"                     # pooled gate cleared
    assert out["calibration"]["status"] == "calibrated"
    assert out["stability"]["stable"] is False
    assert "band" not in out and out["band_withheld"]      # distribution withheld


def test_appreciation_service_serves_band_distribution_but_never_a_single_number(monkeypatch):
    from app import config
    from app.services import investment_areas as areas

    monkeypatch.setattr(config, "APPRECIATION_OUTLOOK_ENABLED", True)
    out = areas.appreciation(None, "12060", history=_multi_cohort_history(60), target_signal=59 / 300)
    assert out["status"] == "research"
    assert out["stability"]["stable"] is True
    assert out["band"]["realized_return_distribution"]["median"] is not None
    assert "predicted_return" not in out and "point_estimate" not in out
    assert out["projection"]["status"] == "signal_band_distribution"


def test_appreciation_service_withholds_band_on_unstable_cohorts(monkeypatch):
    from app import config
    from app.services import investment_areas as areas

    monkeypatch.setattr(config, "APPRECIATION_OUTLOOK_ENABLED", True)
    out = areas.appreciation(None, "12060", history=_recent_unstable_history(60), target_signal=59 / 300)
    assert out["status"] == "research"
    assert "band" not in out
    assert out["projection"]["status"] == "band_withheld_unstable"


def test_appreciation_outlook_reports_insufficient_history_on_single_vintage():
    snapshot = {"metros": [{"hpi": {2023: 100.0, 2025: 110.0 + i}} for i in range(40)]}
    out = appr.appreciation_outlook(snapshot, "36100")
    assert out["status"] == "insufficient_history"
    assert out["calibration"]["observation_count"] == 0
    assert "multi-vintage HPI history is required" in out["required"]


def test_appreciation_service_disabled_by_default_keeps_preview(monkeypatch):
    from app import config

    monkeypatch.setattr(config, "APPRECIATION_OUTLOOK_ENABLED", False)
    out = areas.appreciation(None, "36100", snapshot={"metros": []})
    assert out["status"] == "disabled"
    assert out["projection"]["status"] == "research_preview"


def test_appreciation_service_enabled_withholds_projection_without_backtest(monkeypatch):
    from app import config

    monkeypatch.setattr(config, "APPRECIATION_OUTLOOK_ENABLED", True)
    # A single-vintage panel has no disjoint window. Passed as `history` so this
    # is deterministic regardless of whether a real ladder artifact is packaged.
    single_vintage = {"metros": [{"hpi": {2023: 100.0, 2025: 112.0}}]}
    out = areas.appreciation(None, "36100", history=single_vintage)
    assert out["status"] == "insufficient_history"
    assert out["calibration"]["status"] == "insufficient_history"
    assert out["projection"]["status"] == "research_preview"   # still no forecast
