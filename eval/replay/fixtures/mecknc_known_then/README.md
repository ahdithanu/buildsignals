# Mecklenburg County — Development Velocity v0 known-then candidate set

Built 2026-12-23 from the Mecklenburg County (Charlotte, NC) open permits layer:
`BuildingPermits_Accela/FeatureServer/0` on meckgis.mecklenburgcountync.gov
(public ArcGIS REST, read-only GET; no credentials; not a DealSignal production
source — this is a local eval corpus, not an ingestion activation).

## Why Mecklenburg
One table carries both the signal and the answer key as immutable government event
dates: `issue_date` (the activity we count) and `completion_date`/`is_finaled`
(a realized outcome). That makes a cutoff-safe backtest possible without a separate
outcome source — the gap that leaves the retrospective Columbus corpus UNVALIDATED.

## What this set is
`devvelocity_v0_known_then.mecknc.jsonl` (generated; gitignored): one
canonical-observation row per ISSUED permit, same schema the replay harness already
loads (mirrors `devvelocity_dv_columbus.jsonl`). Counted attribute is
`permit.issued_at` (the protocol allows filed XOR issued; `issue_date` is
Mecklenburg's reliable field). The baseline counts rows per 30-day window.

Reproduce: `python3 -I build_known_then.py <raw_pages_dir> <out.jsonl>`
(raw_pages_dir holds the paged ArcGIS JSON responses, 2000/page).

## MEASURED quality (see quality_receipt.json — all numbers from this build)
- 67,460 records pulled; 62,376 issuance observations emitted (have issue_date,
  after collapsing 601 duplicate permit-number rows → one observation per permit).
- Span 2024-01 → 2026-12, 36 months. NOTE: issuance is a residual tail in 2024
  (1–35/month) and only reaches dense coverage from 2025-03 (177 → 1,219 →
  2,043/month). So the usable evaluable band is far narrower than 36 months — in
  the actual replay only 16 cutoffs scored (see "Result" below).
- Duplicate project rate 0.0 after dedupe (0.0095 / 601 rows raw, pre-dedupe).
- Month gaps 0 (ceiling 0 — PASS).
- Event-date completeness over the WHOLE table 0.9335 (< 0.95 floor). This is a
  cohort artifact: the 4,483 dateless rows are overwhelmingly never-issued
  applications (Closed-Withdrawn 2,239, Cancelled 604, In Review/Pending ~900), which
  do not belong in an issuance series. Over the issuance cohort itself completeness
  is ~0.997 (only ~204 rows show an issued/COC status yet lack a date). `is_issued`
  is unusable (null on every row), so the cohort is defined by presence of issue_date.

## HONESTY CAVEAT (the thing that decides whether this is truly "known-then")
`first_observed_at`/`recorded_at` are set to `issue_date` — a documented PROXY: a
permit issuance is a public record knowable on its issue day. This corpus has NO
independently captured feed-latency timestamp. It reconstructs known-then state from
government event dates only. That is defensible for issuance events (unlike an
arbitrary retrospective capture date) but it is an assumption, and it means this set
cannot prove feed latency — only event-date-based reconstruction.

`completion_date` / `is_finaled` (40,263 / 40,369 rows) are a RICHER future outcome
(did the permitted work actually get built). They are deliberately NOT fed into the
predeclared v0 `sustained_elevated_activity` outcome, which measures persistence of
issuance counts only — changing that outcome post-hoc would be moving goalposts.

## Result (2026-12-25) — HOLD, measured
This set HAS now been run through the real cutoff-safe replay:
`python -m eval.replay.mecknc_run` (in-memory SQLite, no PG needed; the heavier
coverage-attested protocol path is `columbus_snapshot.py`). Reproducible
`run_fingerprint bdddde83…`. Of 29 monthly cutoffs: 16 scored, 13 `unavailable`
(the `activity_baseline` 50k cumulative-cohort cap blacks out all of 2026), 3
fired (2025-04/05/06). Those three firings land exactly on the coverage ramp, so
they are source-onboarding artifacts, not real velocity; `min_fired_signals` (5)
is not met. Verdict: HOLD, for measured reasons, not missing data. Full write-up
and path forward: `docs/signals/2026-12-25-mecknc-dv-backtest.md`.
