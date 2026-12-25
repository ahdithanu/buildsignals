# Development Velocity v0 — first real known-then backtest (Mecklenburg County, NC)

Date: 2026-12-25. Branch: `codex/reviewed-city-expansion`. Local only; no production,
source-activation, or paid calls. The 0-100 DV score remains an **UNVALIDATED**
research output — this run does not change that.

## What ran

`python -m eval.replay.mecknc_run` loads the Mecklenburg known-then permit set
(`eval/replay/fixtures/mecknc_known_then/`) into an isolated in-memory SQLite
snapshot and replays the **real** `development-velocity-v0` signal across 29
monthly cutoffs (2024-08 .. 2026-12), cutoff-safe, through
`develop_velocity` → `activity_baseline` at `as_of=T` only. No PostgreSQL, no
coverage-attestation gate (that heavier protocol-bound path is
`columbus_snapshot.py`). Firing threshold is the predeclared, hashed value
(score ≥ 70), folded into `run_fingerprint` via `series.params`.

Dataset: 67,460 permits pulled from the public Mecklenburg ArcGIS
`BuildingPermits_Accela` layer; 62,376 have an `issue_date` (one issuance
observation each, after collapsing 601 duplicate permit-number rows → one per
permit). `first_observed_at`/`recorded_at` = `issue_date` — a **documented PROXY**
(issuance is a public record knowable on its issue day); there is no
independently captured feed latency.

## Measured result (reproducible; `run_fingerprint bdddde83…`, two identical replays)

| | |
|---|---|
| Cutoffs | 29 monthly |
| Scored (eligible) | 16 |
| `unavailable` (bounded-query) | 13 — all of 2026 |
| Fired (score ≥ 70) | **3**: 2025-04 (100.0), 2025-05 (89.4), 2025-06 (70.6) |
| Score min/median/max | 39.1 / 61.8 / 100.0 |
| `signal_frequency` | 0.1875 (3/16) — under the 0.5 sanity ceiling |
| `lead_time_vs_trailing_baseline` | unavailable (stub metric) |

## Verdict: HOLD — measured, not missing-data

This is the first time DV v0 has run against real multi-year, event-dated data,
and it runs, is cutoff-safe, and reproduces. But the result does **not** validate
the signal, for three concrete, measured reasons:

1. **The three firings coincide with the source's coverage ramp, not a real
   acceleration.** The issuance histogram is a residual tail in 2024
   (1–35/month) and only reaches dense coverage from **2025-03** (177 → 1,219 →
   2,043/month). The 2025-04/05/06 firings have sparse-2024 baseline windows
   (~20/mo) against a dense current window (~2,000/mo), so the z-score saturates
   and the score pins at/near 100. DV v0 cannot distinguish "more permits
   happening" from "more permits being captured" — the classic known-then trap.
   These firings must not be counted as true positives.
2. **`min_fired_signals` (5) is not met (3), and the firings are not independent
   of the coverage change** — the predeclared protocol's sample floor fails.
3. **The `activity_baseline` cumulative-cohort cap blacks out 2026.**
   `MAX_HISTORY_ROWS = 50000` counts *all* cohort rows ≤ T (not just the 210-day
   window); a high-volume county crosses 50k cumulative issuances in late 2025,
   so every 2026 cutoff returns `bounded_query_exceeded` → `unavailable`. DV v0's
   counting layer was sized for Columbus-scale volume; it does not scale to a
   high-volume county without an incremental/windowed count.

## What this buys us / path forward

- The replay harness + real-DV bridge are proven end-to-end on real data
  (reproducible fingerprint, no leakage, honest abstentions).
- To get a *clean* known-then validation we need a source with **stable,
  dense multi-year coverage** (so the baseline isn't a coverage onramp) that also
  stays under the row cap — e.g. NYC DOB or SF with a windowed cohort query, or
  lifting `activity_baseline` to count per-window incrementally instead of
  materializing the whole cumulative cohort.
- The richer outcome fields captured but deliberately **not** fed into the v0
  outcome (`is_finaled` 39,881; `completion_date` 39,775; `co_required` 12,870)
  remain available for a future filed→issued→completed lifecycle protocol.

Reproduce: `python -m eval.replay.mecknc_run` (writes
`eval/replay_results/<run_id>/`, gitignored). Rebuild the set:
`python eval/replay/fixtures/mecknc_known_then/build_known_then.py <raw_dir> <out.jsonl>`.
