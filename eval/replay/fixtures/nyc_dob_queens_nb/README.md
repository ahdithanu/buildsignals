# NYC DOB (Queens, New Building) — Development Velocity v0 known-then set

Built 2026-12-25 from NYC Open Data **"DOB Permit Issuance"** (dataset `ipu4-2q9a`,
the legacy BIS system) via the public Socrata API (read-only GET, no credentials;
a LOCAL eval corpus, not a DealSignal production source or ingestion activation).

## Why this cohort (vs Mecklenburg)
Mecklenburg's backtest was a HOLD because its dense coverage only began 2025-03, so
the only firings were a source-onboarding artifact. This cohort was chosen to remove
that confound: **New Building (NB) job issuances in Queens** have dense, stable
coverage from ~2000, with *genuine economic variation* — the 2004-2007 construction
boom (~210 jobs/month) and the visible 2008 crash (2,608 → 1,166 → 708 jobs/year).
A firing here reflects real activity, not coverage turning on.

## What this set is
`devvelocity_v0_known_then.nyc_queens_nb.jsonl` (generated; gitignored): one
canonical-observation row per **unique NB job** (`job__`), dated at the job's
**earliest** `issuance_date` = "a new building was authorized to start construction".
The raw dataset has ~6 permit rows per job (EQ/FO/PL/SP/renewals); collapsing to the
earliest issuance per job makes `job__` the unique external key and counts
new-building starts, not permit transactions. Counted attribute `permit.issued_at`;
geography `{city: "Queens", state: "NY"}`.

Reproduce (raw_dir/pages/*.json = paged Socrata responses for
`$where=job_type='NB' AND borough='QUEENS' AND issuance_date IS NOT NULL`):
`python eval/replay/fixtures/nyc_dob_queens_nb/build_known_then.py <raw_dir> <out.jsonl>`

## MEASURED quality (see quality_receipt.json)
- 180,874 permit rows → 30,715 distinct NB jobs → 30,713 observations emitted.
- Event-date completeness 0.9999 (floor 0.95 — PASS). Duplicate rate 0.0 (job__ unique).
- Stable evaluation band **2001-2019**: 228 months, 22,778 jobs, **0 month-gaps — PASS**.
- Excluded as coverage artifacts: 1989-1999 onboarding ramp; the COVID-19 construction
  shutdown (2020-04 = 0 jobs, 2020-05 = 1); the post-2021 DOB NOW migration taper
  (2022:191, 2023:78, 2024:30). These are documented, not silently dropped.

## HONESTY CAVEAT
`first_observed_at`/`recorded_at` = earliest `issuance_date` — a documented PROXY
(issuance is a public record knowable that day). No independently captured feed
latency. Richer future-outcome fields captured but NOT fed into the v0 outcome:
`expiration_date`, `job_start_date`, `permit_status` (for a future lifecycle protocol).

## Result (2026-12-25) — HOLD, but no confound; blocked by the counting-layer cap
`python -m eval.replay.nyc_queens_nb_run` (in-memory SQLite, no PG). Reproducible
`run_fingerprint 2336e434…`. Of 228 monthly cutoffs (2001-01 .. 2019-12):
**78 eligible, 7 fired, 150 unavailable.** The 7 firings all fall in 2001-2007 — the
real construction boom — with no false firings in the evaluable window;
`signal_frequency` 0.0897 (< 0.5 ceiling); `min_fired_signals` (5) met.

But the evaluable window is truncated at **2007-06**: the cohort crosses
`activity_baseline.MAX_COHORT_ROWS = 20000` (cumulative distinct records) in mid-2007,
so every 2007-07+ cutoff returns `bounded_query_exceeded`. The 2008 crash — the
natural test of whether a firing predicted *sustained* vs *reverted* activity — is
therefore unobservable, so the predeclared `sustained_elevated_activity` outcome
cannot be scored end-to-end. Verdict: HOLD, blocked by the counting layer's
cumulative-cohort cap, NOT by a data/coverage confound (the cohort is clean).

**Update (same day): the cap was fixed.** `activity_baseline` now bounds the cohort
to the window span `[start, end)` after choosing the latest interpretation, so
`MAX_COHORT_ROWS` limits what a 210-day window needs rather than cumulative history.
Re-running this cohort is now **228/228 cutoffs evaluable (0 unavailable), 19 fired**
(`run_fingerprint 0db0cf08…`) — firings span both real construction booms (2004-2007,
2015-2019) and the 2008-2013 bust stays quiet (sub-50 scores). The predeclared
`sustained_elevated_activity` outcome scoring is still the next step. Full write-up:
`docs/signals/2026-12-25-nyc-dob-queens-dv-backtest.md`.
