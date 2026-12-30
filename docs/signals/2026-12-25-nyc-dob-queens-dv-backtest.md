# Development Velocity v0 — second known-then backtest (NYC DOB, Queens New Buildings)

Date: 2026-12-25. Branch: `codex/reviewed-city-expansion`. Local only; no production,
source-activation, or paid calls. The 0-100 DV score remains **UNVALIDATED**.

Follows the Mecklenburg backtest (`docs/signals/2026-12-25-mecknc-dv-backtest.md`),
which was a HOLD because its only firings coincided with the source coverage ramp.
This run was designed to remove that confound.

## Cohort
NYC Open Data "DOB Permit Issuance" (`ipu4-2q9a`, legacy BIS). One observation per
**unique New Building job** (`job__`) in **Queens**, at its earliest `issuance_date`
("new building authorized to start"). 30,713 observations, completeness 0.9999,
0 month-gaps in the 2001-2019 band. Chosen because Queens NB issuances have dense,
stable multi-decade coverage with **real economic variation** — the 2004-2007 boom
and the 2008 crash are both visible in the raw yearly counts — so a firing reflects
activity, not source onboarding. `first_observed_at` = issuance date (documented
PROXY). See the fixture README for build/quality detail.

## Measured result (reproducible; `run_fingerprint 2336e434…`, two identical replays)

`python -m eval.replay.nyc_queens_nb_run`, 228 monthly cutoffs 2001-01 .. 2019-12:

| | |
|---|---|
| Eligible (scored) | 78 (2001-01 .. **2007-06**) |
| Unavailable (bounded-query) | 150 (2007-07 .. 2019-12) |
| Fired (score ≥ 70) | **7** — all in 2001-2007 (2001, 2002, 2004, 2005, 2006×2, 2007) |
| Score min/median/max | 0.0 / 52.2 / 100.0 |
| `signal_frequency` | 0.0897 (7/78) — under the 0.5 ceiling |
| `min_fired_signals` (5) | met |

## Two findings

**1. No coverage confound this time — the signal tracks the real cycle.** Every
firing lands in the 2001-2007 construction boom; there are no false firings in the
evaluable window, and the firing rate (9%) is well under the sanity ceiling. This is
a materially more credible picture than Mecklenburg: DV v0 fired when Queens
new-building activity was genuinely elevated.

**2. The counting layer's cumulative-cohort cap blocks the decisive test.** The
evaluable window ends at 2007-06 because the cohort crosses
`activity_baseline.MAX_COHORT_ROWS = 20000` (cumulative distinct latest records) in
mid-2007 (cum through 2006 = 18,971; through 2007 = 21,071). Every later cutoff
returns `bounded_query_exceeded`. So the **2008 crash and recovery — the natural
test of whether a firing predicted _sustained_ vs _reverted_ activity — is
unobservable**, and the predeclared `sustained_elevated_activity` outcome cannot be
scored end-to-end.

## Verdict: HOLD — but the blocker is now a single, fixable code limit

Not a data/coverage problem (the cohort is clean and well-behaved). The one thing
standing between this and a real validation is that `activity_baseline` bounds its
eligible query on *all* history ≤ T (`MAX_HISTORY_ROWS` 50k, `MAX_COHORT_ROWS` 20k)
while the signal only reads the ~210-day window `[start, as_of]`
(`baseline_periods + 1` × `period_days`). This was also Mecklenburg finding #3; NYC
isolates it cleanly.

**Proposed unlock (product-code change, needs sign-off):** bound the eligible query
in `activity_baseline` to the window span `[start, as_of]` instead of all history
≤ T. Per-cutoff cohort size then stays in the hundreds regardless of how long the
source has existed, the caps still guard genuinely huge single-window spikes, and
the full 2001-2019 Queens band (plus any high-volume multi-year source) becomes
evaluable. Cutoff-safety is unchanged (the window is still `≤ as_of`), but this
touches the live DV route's service and its tests, so it is proposed, not applied.

Reproduce: `python -m eval.replay.nyc_queens_nb_run`. Rebuild the set:
`python eval/replay/fixtures/nyc_dob_queens_nb/build_known_then.py <raw_dir> <out.jsonl>`.

## Update (same day): cap fixed → full span now evaluable

The proposed unlock was implemented: `activity_baseline` now bounds the cohort to
the window span `[start, end)` *after* choosing the latest interpretation (so
`MAX_COHORT_ROWS` limits the records a 210-day window needs, not cumulative
history), with equal-time ambiguity still detected over the full latest set.
Cutoff-safety unchanged; 116 replay/activity/velocity tests pass. (This also
resolves Mecklenburg finding #3.)

Re-running the same cohort (reproducible `run_fingerprint 0db0cf08…`):

| | before fix | after fix |
|---|---|---|
| Eligible cutoffs | 78 (ends 2007-06) | **228 (full 2001-2019)** |
| Unavailable | 150 | **0** |
| Fired | 7 (boom only) | **19** |
| `signal_frequency` | 0.09 | 0.083 |

The firings now span **both real NYC construction booms — 2004-2007 and
2015-2019** — while the **2008-2013 bust shows no firings and sub-50 scores**
(2008-06: 49.2, 2011-06: 49.8). The signal tracks the real cycle and goes quiet
in the downturn: a qualitatively sensible result, and the first DV backtest that
runs cleanly end-to-end over a full economic cycle.

## Update 2 (same day): predeclared-outcome scoring wired and run

The predeclared `sustained_elevated_activity` outcome is now scored end-to-end.
`eval/replay/dv_outcomes.py` is a cutoff-safe extractor implementing the exact
rule from `fixtures/dv_v0_evaluation_protocol.json` — a firing at T is POSITIVE
iff the per-window permit count is ≥ the trailing baseline mean known at T in
EACH of the next H=3 consecutive 30-day windows, read only through the hardened
`activity_baseline` at `as_of = T + H·30 + lag` (so it uses only information
available strictly after T; a later correction cannot leak in). The runner feeds
those outcomes to `eval/replay/evaluate.py::evaluate_outcomes`.

Measured on the 19 firings (all evaluable; reproducible):

| metric | value | predeclared bar |
|---|---|---|
| fired & sustained | **10 / 19** | — |
| false-positive rate | **0.474** (9/19, Wilson [0.27, 0.68]) | ≤ 0.33 → **exceeds** |
| hit rate | 0.526 (Wilson [0.32, 0.73]) | — |
| subsequent-outcome, fired vs non-fired | **0.526 vs 0.234** (median 1.0 vs 0.0) | — |
| formal verdict | **`corpus_not_qualified` (HOLD)** | — |

Two honest reads:
- **The signal carries real information.** A fired cutoff is followed by sustained
  elevated activity 0.53 of the time versus 0.23 for a non-fired cutoff — more
  than double. It is not noise.
- **But at the predeclared firing threshold (score ≥ 70) it misses the predeclared
  bar:** 47% of firings revert within 3 months, above the 0.33 false-positive
  tolerance. The threshold was predeclared and hashed, so this is a genuine
  fail-on-tolerance, not something tunable after the fact.

The formal `verdict` is `corpus_not_qualified` → HOLD regardless, because the
protocol declares the P0.8 precondition (an independently coverage-attested,
rights-cleared historical corpus) and the NYC set is a local eval corpus without
that attestation. So no validation claim is made; the value here is the measured
discrimination and the measured threshold miss.

Outputs: `eval/replay_results/<run_id>/outcome_evaluation.json` + `outcomes.json`
(gitignored; regenerate with `python -m eval.replay.nyc_queens_nb_run`). Extractor
regression tests: `tests/test_dv_outcomes.py`.

## Update 3 (same day): exploratory threshold sweep

`python -m eval.replay.dv_threshold_sweep`. **Exploratory only — the predeclared,
hashed threshold stays 70; no value below is adopted.** The
`sustained_elevated_activity` outcome is a per-cutoff property computed once and
independent of any threshold, so a candidate threshold only reselects which scored
cutoffs count as "fired". Over all 228 scored cutoffs:

| thr | fired | freq | revert | fp_rate | ≥min(5) | ≤tol(0.33) |
|----:|------:|-----:|-------:|--------:|:--:|:--:|
| 55 | 73 | 0.320 | 38 | 0.521 | ✓ | ✗ |
| 60 | 45 | 0.197 | 23 | 0.511 | ✓ | ✗ |
| 65 | 27 | 0.118 | 12 | 0.444 | ✓ | ✗ |
| **70** | **19** | **0.083** | **9** | **0.474** | ✓ | ✗ (predeclared) |
| 75 | 8 | 0.035 | 3 | 0.375 | ✓ | ✗ |
| 85 | 5 | 0.022 | 2 | 0.400 | ✓ | ✗ |
| 90 | 4 | 0.018 | 1 | 0.250 | ✗ | ✓ |
| 95 | 2 | 0.009 | 1 | 0.500 | ✗ | ✗ |

**Conclusion — the sweep reinforces the HOLD, it does not rescue it.** There is no
threshold with an adequate sample (≥5 fires) that gets the false-positive rate to
≤ 0.33: the only row under tolerance (thr=90, fpr 0.25) has just 4 fires, below
the predeclared `min_fired_signals` floor → `inconclusive_insufficient_sample`.
The FP rate is roughly flat at ~0.4–0.5 across the whole usable range, so raising
the threshold mostly just shrinks the sample rather than improving precision. This
is not a "miscalibrated at 70" problem: at every adequately-sampled operating
point ~half of fires revert within H=3 windows. The signal has real discriminative
lift (fired 0.53 vs non-fired 0.23 sustained) but is not precise enough, at any
adequately-sampled threshold, to meet the predeclared bar on this cohort.

Next levers: this is now a signal-design question, not a threshold-choice one —
e.g. a longer/different persistence definition, a smoothing or trend requirement
on the score, or seasonal control — each a change to the method that would need
its own predeclared protocol and fresh evaluation. A second qualified market would
test whether the ~0.5 revert rate is Queens-specific. Independent P0.8 corpus
attestation remains required before any "validated" claim regardless.
