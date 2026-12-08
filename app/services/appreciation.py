"""Appreciation outlook — the LAST and most gated layer of the investment-area
track. A metro's research rank (momentum/supply percentiles, ICP tier) is a
RELATIVE growth signal; turning it into an appreciation projection requires proof
that the signal actually predicted realized forward price change OUT OF SAMPLE.

This module is that proof gate, not a forecast generator:
  * `backtest()` measures, from a panel of (as-of signal, realized forward
    return, horizon) observations, whether the signal has demonstrated skill
    (rank correlation + top/bottom tercile lift) at each horizon. Pure.
  * `appreciation_outlook()` derives those observations from a snapshot and only
    ever returns a projection once the panel clears the skill bar.

The packaged 2025 reference holds a single HPI vintage pair per metro (2023 &
2025) — that pair IS the momentum signal, so it alone gives no disjoint forward
window to backtest. A multi-vintage HPI ladder (`hpi_history`) supplies the
backtest panel instead; until that artifact is packaged (a separate, gated FHFA
capture) the outlook is `insufficient_history` and NO appreciation number is
produced. Even once the panel exists, a figure is emitted only if the gate
clears — emitting one before then would be a predicted return, which this product
never makes. The layer is additionally gated OFF by default
(APPRECIATION_OUTLOOK_ENABLED) so it stays dark until explicitly enabled.
"""
from __future__ import annotations

import math
from collections import Counter, defaultdict
from statistics import mean

MODEL_VERSION = "appreciation-backtest-v0.1"

# Gate thresholds. A horizon is "calibrated" only with enough out-of-sample
# observations AND a positive rank correlation that clears noise. Deliberately
# conservative — a floor for showing ANY projection, never a performance claim.
MIN_OBSERVATIONS_PER_HORIZON = 30
MIN_HORIZONS = 1
MIN_RANK_CORRELATION = 0.2

# Signal-band distribution: how many quantile bands to split the signal into, and
# the minimum realized observations in a band before its distribution is shown.
SIGNAL_BANDS = 5
MIN_BAND_OBSERVATIONS = 10

# Per-cohort stability gate. A pooled rank correlation can be carried by a single
# favorable regime, so clearing the pooled bar is necessary but not sufficient to
# show a distribution. The band is served only when the signal is ALSO skillful
# across as-of cohorts — in particular the most recent one, the regime nearest the
# present and the one a current metro would extrapolate from. At least this many
# measurable cohorts are needed to judge stability at all; a single-cohort panel
# can never be called stable, because one regime cannot evidence cross-regime
# stability. The per-cohort bar reuses MIN_RANK_CORRELATION.
MIN_STABLE_COHORTS = 2


def _number(value) -> bool:
    return type(value) in (int, float) and math.isfinite(value)


def _ranks(values):
    # Average rank for ties; source order has no effect.
    counts, ranks, position = Counter(values), {}, 0
    for value in sorted(counts):
        ranks[value] = position + (counts[value] + 1) / 2
        position += counts[value]
    return [ranks[v] for v in values]


def rank_correlation(pairs):
    """Spearman rank correlation of (x, y) pairs. None when undefined (fewer than
    two points, or no variation on either axis). Pure."""
    pairs = [(x, y) for x, y in pairs if _number(x) and _number(y)]
    if len(pairs) < 2:
        return None
    xr, yr = _ranks([x for x, _ in pairs]), _ranks([y for _, y in pairs])
    mx, my = mean(xr), mean(yr)
    sxx = sum((r - mx) ** 2 for r in xr)
    syy = sum((r - my) ** 2 for r in yr)
    if sxx <= 0 or syy <= 0:
        return None
    sxy = sum((a - mx) * (b - my) for a, b in zip(xr, yr))
    return sxy / math.sqrt(sxx * syy)


def _tercile_lift(obs):
    """Mean realized return of the top signal third minus the bottom third.
    None when there are too few observations to split."""
    if len(obs) < 3:
        return None
    ordered = sorted(obs, key=lambda o: o["signal"])
    k = len(ordered) // 3
    if k == 0:
        return None
    bottom = mean(o["realized_return"] for o in ordered[:k])
    top = mean(o["realized_return"] for o in ordered[-k:])
    return top - bottom


def backtest(observations, *, min_observations=MIN_OBSERVATIONS_PER_HORIZON,
             min_horizons=MIN_HORIZONS, min_rank_correlation=MIN_RANK_CORRELATION):
    """Measure out-of-sample signal skill from (signal, realized_return,
    horizon_years) observations, grouped by horizon. Pure: no DB, no clock.
    `status` is 'calibrated' only when at least `min_horizons` horizons each have
    enough observations and a rank correlation clearing `min_rank_correlation`."""
    groups = defaultdict(list)
    for obs in observations:
        horizon = obs.get("horizon_years")
        if (isinstance(horizon, int) and horizon >= 1
                and _number(obs.get("signal")) and _number(obs.get("realized_return"))):
            groups[horizon].append({"signal": obs["signal"],
                                    "realized_return": obs["realized_return"]})
    horizons = []
    for horizon in sorted(groups):
        obs = groups[horizon]
        corr = rank_correlation([(o["signal"], o["realized_return"]) for o in obs])
        lift = _tercile_lift(obs)
        calibrated = (len(obs) >= min_observations and corr is not None
                      and corr >= min_rank_correlation)
        horizons.append({
            "horizon_years": horizon, "observations": len(obs),
            "rank_correlation": round(corr, 3) if corr is not None else None,
            "tercile_lift": round(lift, 4) if lift is not None else None,
            "calibrated": calibrated,
        })
    calibrated_horizons = [h for h in horizons if h["calibrated"]]
    status = "calibrated" if len(calibrated_horizons) >= min_horizons else "insufficient_history"
    return {
        "model_version": MODEL_VERSION, "status": status, "horizons": horizons,
        "observation_count": sum(h["observations"] for h in horizons),
        "min_observations_per_horizon": min_observations,
        "min_rank_correlation": min_rank_correlation,
    }


def observations_from_snapshot(snapshot):
    """Out-of-sample (signal as-of t1, realized return over the disjoint [t1, t2])
    observations derivable from a snapshot's HPI vintages. For vintages
    t0 < t1 < t2, the signal is the momentum known at t1 (hpi[t1]/hpi[t0]-1) and
    the realized return is the strictly-later window (hpi[t2]/hpi[t1]-1).

    Windows are tiled NON-OVERLAPPING: after emitting a (t0, t1, t2) observation
    the next one begins at t2, so no return interval is ever reused across
    observations (consecutive windows share only a single price level, never a
    return period). Overlapping windows would autocorrelate the panel and
    overstate its effective sample size; non-overlapping tiling keeps each
    observation statistically independent at the cost of fewer of them.

    The packaged 2025 reference holds a single pair (2023 & 2025) per metro, which
    yields NO observations; this becomes nonempty only when a multi-vintage HPI
    ladder is packaged (see `hpi_history`). Pure."""
    observations = []
    for metro in snapshot.get("metros", []):
        hpi = metro.get("hpi", {})
        vintages = sorted(y for y in hpi
                          if isinstance(y, int) and _number(hpi.get(y)) and hpi[y] > 0)
        i = 0
        while i + 2 < len(vintages):
            t0, t1, t2 = vintages[i], vintages[i + 1], vintages[i + 2]
            signal = hpi[t1] / hpi[t0] - 1          # momentum known AS OF t1
            realized = hpi[t2] / hpi[t1] - 1        # strictly-later, disjoint window
            if _number(signal) and _number(realized):
                observations.append({"signal": signal, "realized_return": realized,
                                     "horizon_years": t2 - t1, "as_of": t1})
            i += 2                                   # step past t2: non-overlapping returns
    return observations


def cohort_rank_correlations(observations):
    """Rank correlation of (signal, realized_return) within each as-of year, not
    just pooled. A result that holds across several distinct as-of cohorts is far
    harder to explain away as one favorable regime carrying a pooled number. Pure."""
    groups = defaultdict(list)
    for obs in observations:
        as_of = obs.get("as_of")
        if isinstance(as_of, int) and _number(obs.get("signal")) and _number(obs.get("realized_return")):
            groups[as_of].append((obs["signal"], obs["realized_return"]))
    cohorts = []
    for as_of in sorted(groups):
        corr = rank_correlation(groups[as_of])
        cohorts.append({"as_of": as_of, "observations": len(groups[as_of]),
                        "rank_correlation": round(corr, 3) if corr is not None else None})
    return cohorts


def cohort_stability(observations, *, min_rank_correlation=MIN_RANK_CORRELATION,
                     min_cohorts=MIN_STABLE_COHORTS):
    """Whether the signal's skill is STABLE across as-of cohorts, not carried by a
    single regime. Pure. `stable` requires all of: at least `min_cohorts` cohorts
    with a measurable rank correlation; the MOST RECENT measurable cohort clearing
    the bar (it is the regime nearest the present); and at least half of the
    measurable cohorts clearing it. A single-cohort panel is never stable — one
    regime cannot evidence stability across regimes. `reason` names the first
    unmet condition (None when stable)."""
    cohorts = cohort_rank_correlations(observations)
    measurable = [c for c in cohorts if c["rank_correlation"] is not None]
    passing = [c for c in measurable if c["rank_correlation"] >= min_rank_correlation]
    most_recent = max(measurable, key=lambda c: c["as_of"]) if measurable else None
    recent_passes = most_recent is not None and most_recent["rank_correlation"] >= min_rank_correlation
    enough = len(measurable) >= min_cohorts
    majority = bool(measurable) and len(passing) * 2 >= len(measurable)
    stable = enough and recent_passes and majority
    if stable:
        reason = None
    elif not enough:
        reason = (f"only {len(measurable)} measurable as-of cohort(s); at least "
                  f"{min_cohorts} are required to judge stability across regimes")
    elif not recent_passes:
        reason = (f"the most recent cohort ({most_recent['as_of']}) rank correlation "
                  f"{most_recent['rank_correlation']} is below the {min_rank_correlation} bar")
    else:
        reason = (f"only {len(passing)} of {len(measurable)} measurable cohorts clear "
                  f"the {min_rank_correlation} bar")
    return {
        "stable": stable, "cohorts": cohorts,
        "measurable_cohorts": len(measurable), "passing_cohorts": len(passing),
        "most_recent": most_recent,
        "min_rank_correlation": min_rank_correlation, "min_cohorts": min_cohorts,
        "reason": reason,
    }


def _percentile(ordered, q):
    """Linear-interpolated percentile of a pre-sorted list, q in [0, 1]."""
    if not ordered:
        return None
    if len(ordered) == 1:
        return ordered[0]
    pos = q * (len(ordered) - 1)
    lo = math.floor(pos)
    hi = math.ceil(pos)
    if lo == hi:
        return ordered[lo]
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (pos - lo)


def signal_band(observations, target_signal, *, bands=SIGNAL_BANDS,
                min_band_observations=MIN_BAND_OBSERVATIONS):
    """The realized forward-return DISTRIBUTION of the historical observations whose
    as-of signal sits in the same quantile band as `target_signal`. This is the
    product's appreciation output: what metros with comparable momentum actually
    went on to do, as a distribution — never a single predicted return for the
    target metro. Returns None when there is too little history to band. Pure."""
    obs = [o for o in observations if _number(o.get("signal")) and _number(o.get("realized_return"))]
    if not _number(target_signal) or len(obs) < bands * min_band_observations:
        return None
    signals = sorted(o["signal"] for o in obs)
    edges = [_percentile(signals, b / bands) for b in range(bands + 1)]
    index = 0
    while index < bands - 1 and target_signal >= edges[index + 1]:
        index += 1
    lo, hi = edges[index], edges[index + 1]
    members = sorted(o["realized_return"] for o in obs if lo <= o["signal"] <= hi)
    if len(members) < min_band_observations:
        return None
    return {
        "signal_band": [round(lo, 4), round(hi, 4)],
        "band_index": index, "bands": bands, "observations": len(members),
        "realized_return_distribution": {
            "p10": round(_percentile(members, 0.10), 4),
            "p25": round(_percentile(members, 0.25), 4),
            "median": round(_percentile(members, 0.50), 4),
            "p75": round(_percentile(members, 0.75), 4),
            "p90": round(_percentile(members, 0.90), 4),
            "mean": round(mean(members), 4),
        },
    }


_REQUIRED = (
    "An appreciation projection is shown only after the metro signal demonstrates "
    "out-of-sample skill against realized forward price change. The packaged "
    "reference holds a single HPI vintage pair (the momentum signal itself), so "
    "there is no disjoint forward window to backtest; multi-vintage HPI history is "
    "required before any projection can be produced."
)
_LIMITATIONS = (
    "Appreciation is the last and most gated layer: a projection is withheld until a backtest clears the skill bar.",
    "Research relative-growth signal, not an expected return; metro home-price research does not establish parcel or retail returns.",
    "The backtest needs multiple HPI vintages per metro to form disjoint signal and realized-return windows; the 2025 reference has one pair.",
    "A calibrated outlook presents the realized forward-return distribution for a signal band, never a single predicted return.",
    "Signal skill is regime-dependent: on the packaged ladder the pooled rank correlation is carried by the mid-decade cohorts, while the earliest and most recent as-of cohorts are weak — read the per-cohort numbers, not just the pooled figure.",
    "The comparable-momentum distribution is shown only when per-cohort skill is STABLE across as-of cohorts, including the most recent; a strong pooled correlation carried by one regime does not clear this gate and the distribution is withheld.",
    "The band distribution is wide and bands overlap heavily; higher momentum shifts the distribution but does not narrow the uncertainty for any single metro.",
)


def appreciation_outlook(snapshot, cbsa, *, target_signal=None):
    """Research appreciation outlook for a metro. Returns an outlook ONLY once the
    signal clears the pooled backtest; otherwise reports insufficient_history with
    exactly what is missing. When calibrated it reports per-as-of-cohort rank
    correlations and a `stability` verdict, and serves the realized forward-return
    DISTRIBUTION of comparable-momentum metros (given `target_signal`) only when
    that skill is STABLE across cohorts — never a single predicted return, and
    never when a strong pooled figure rests on one regime. Pure (snapshot only —
    no tenant data, no clock)."""
    observations = observations_from_snapshot(snapshot)
    report = backtest(observations)
    if report["status"] != "calibrated":
        return {"status": "insufficient_history", "model_version": MODEL_VERSION,
                "cbsa": cbsa, "calibration": report, "required": _REQUIRED,
                "limitations": list(_LIMITATIONS)}
    stability = cohort_stability(observations)
    if stability["stable"]:
        note = ("Signal is backtested and its skill is stable across as-of cohorts, "
                "including the most recent. Shown is the realized forward-return "
                "DISTRIBUTION of metros whose momentum was comparable — a historical "
                "distribution, not a single predicted return for this metro.")
    else:
        note = ("Signal clears the pooled backtest but its skill is NOT stable across "
                "as-of cohorts (" + stability["reason"] + "), so the "
                "comparable-momentum distribution is withheld.")
    outlook = {
        "status": "research", "model_version": MODEL_VERSION, "cbsa": cbsa,
        "calibration": report,
        "cohorts": stability["cohorts"],
        "stability": stability,
        "note": note,
        "limitations": list(_LIMITATIONS),
    }
    band = (signal_band(observations, target_signal)
            if target_signal is not None and stability["stable"] else None)
    if band is not None:
        outlook["band"] = band
    elif target_signal is not None and not stability["stable"]:
        outlook["band_withheld"] = stability["reason"]
    return outlook
