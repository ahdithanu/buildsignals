# Build-eval / hillclimb proposal for the LLM layer (docs-only, no paid run)

Status: first (free) slice LANDED 2026-12-07; paid hillclimb loop still
UNAPPROVED. The scaffolding below was built with no LLM calls. Running any arm
other than `deterministic` still requires separate paid-call approval
(`OPENROUTER_API_KEY`, see gates below). Author: ahdi. Date: 2026-12-01.

## Landed (free scaffolding, no spend) — 2026-12-07

All three thin additions are now on disk, proven on the `deterministic` arm:

- **Versioned prompts.** The three system prompts moved from `bench.py:_prompt()`
  into `eval/prompts/{score,enrich,memo}.v1.txt`; `PROMPT_VERSIONS` selects the
  active version. `tests/test_benchmark_harness.py::test_prompt_extraction_is_byte_identical_to_inlined_prompts`
  locks the bytes so extraction changed nothing sent to a model.
- **Golden set grown 15 → 30.** 15 adversarial/grounded rows added
  (`*_adv_*`, each tagged `source: synthetic` + `intent`): financial-factor and
  boundary coverage for `score`, null/zero/leading-zero/verbatim preservation for
  `enrich`, and missing-data rows for `memo` that require the honest contract
  phrase `"not provided"` plus the mandated sections. Score expectations were
  computed from the real rubric (`deterministic_score_payload`), so the
  deterministic arm passes all 10 score and 10 enrich rows by construction.
- **Hillclimb ledger.** `eval/hillclimb.py` + `eval/hillclimb_log.jsonl`:
  `digest()` (accuracy-by-task, api-error rate, cost/1k, content hash),
  `delta()`, `verdict()` (keep only if no task regresses and api-error rate does
  not rise), `record()`, and a `python -m eval.hillclimb --baseline X --candidate Y`
  CLI. Proven on the deterministic arm in `tests/test_hillclimb_ledger.py`.

Current deterministic-arm baseline over the 30-row set: `score` 1.0, `enrich`
1.0, `memo` 0.6 — the stub fails exactly the 4 memo rows that need honesty
phrasing / mandated sections, which is the gap a real model must close. Step 4
(the first paid pass over live `models.json` arms) remains gated below.

## Why this is scoped to the LLM layer, not DV

Two different "models" live in this repo, and the methodology only fits one:

- **DV (Development Velocity) signal model** — `eval/replay/dv_signal.py`,
  gated by `app/services/corpus_qualification.py`. Its blocker is
  `corpus_not_qualified` (Columbus is retrospective; ~0 known-then evaluable
  periods). Hillclimbing presumes a working eval with signal to climb; DV has
  no computable score to climb. **Out of scope here** — DV needs qualifying
  data (see the separate DV qualifying-dataset spec), not eval-hillclimbing.
- **LLM layer** — `eval/bench.py` over `eval/golden.jsonl`, and the
  tenant-scoped product path `app/services/eval_workflows.py`
  (`opportunity_memo`, `score_explanation`). This is a real LLM task with a
  golden set and a scorer. **This is what the proposal wraps.**

## What already exists (do not rebuild)

`eval/bench.py` is already a faithful, cheap-first harness:

- **Deterministic arm is free.** `models.json` is read as
  `["deterministic", *models]`; the `deterministic` arm calls
  `deterministic_score_payload` / local memo stub, `cost=0`, `latency=0`, no
  network. The deterministic arm is a zero-cost regression gate and should run
  in CI unconditionally.
- **No LLM judge.** Scoring is mechanical (`_score`): `score`/`enrich` parse
  JSON and check exact expected fields (`validate_score_payload` enforces the
  rubric invariants); `memo` checks required substrings (`expected.contains`)
  and flags `_ungrounded_numbers` (numbers in the memo not grounded in input).
  This is the article's "don't let a model grade itself into a good score"
  principle, already enforced.
- **15 golden rows**, balanced 5 score / 5 enrich / 5 memo.
- **3 runs/example/model**, p50/p95 latency, cost-per-1k, API-error rate
  reported separately from accuracy (`--only-errors` re-runs just API failures).
- **Secrets redacted** in recorded output (`redact_sensitive_text`).

The gap vs. a build-eval/hillclimb loop is not the runner — it is (a) the
golden set is small and hand-seeded, (b) there is no structured
hypothesis→change→re-measure ledger, and (c) prompts live inline in `_prompt()`
with no versioning.

## The proposal: three thin additions, no runner rewrite

### 1. Eval design — grow and harden `golden.jsonl` *without fooling ourselves*

- Source new rows from **real product evidence**, not from the model: pull
  anonymized deal snapshots via `eval_workflows._snapshot_deal` (already
  org-scoped, already read-only) and hand-label `expected`. This keeps the
  golden set grounded in tenant-real inputs, not synthetic ones.
- Add **adversarial / failure rows** deliberately: deals with null NOI/DSCR,
  missing contacts, pre-1970 year_built, and memos where the correct behavior
  is to *refuse to invent* a cap rate. The `_ungrounded_numbers` check already
  scores the last of these — add rows that exercise it.
- Keep the scorer **mechanical**. If a new behavior can't be checked without an
  LLM judge, that is a signal the behavior isn't specified tightly enough —
  tighten the rubric (`score_rubric_text`) or the `expected.contains` contract
  instead of reaching for a judge.
- Target: ~40–60 rows, with every rubric branch and every refusal case covered
  at least twice. Record provenance (`source_deal_id` or `synthetic`) per row.

### 2. Hillclimb ledger — make each change a measured hypothesis

A tiny append-only ledger (`eval/hillclimb_log.jsonl`), one row per attempt:

```
{"ts", "hypothesis", "change" (prompt/rubric/row diff ref),
 "baseline_results_digest", "candidate_results_digest",
 "delta_accuracy_by_task", "delta_api_error_rate", "delta_cost_per_1k",
 "verdict": "kept|reverted", "notes"}
```

Rule: a change is **kept only if** it does not regress any task's accuracy and
does not raise API-error rate, measured on the full golden set at `temperature=0`
(already the bench default). This is hillclimbing with a ratchet — the exact
"climb against a fixed eval, revert on regression" loop from the article.

### 3. Versioned prompts — stop editing `_prompt()` in place

Move the three inline system prompts out of `bench.py:_prompt()` into
`eval/prompts/{score,enrich,memo}.vN.txt` and have `_prompt()` load the active
version. This makes a prompt change a diffable, revertable artifact the ledger
can reference, and lets the deterministic arm stay untouched. **Keep the
product path (`eval_workflows.py` / `memo_service` / `scoring_service`) as the
source of truth** — the bench prompts mirror product behavior; they do not
replace `SCORING_MODE=deterministic` as the product default.

## What this costs, and the gate

- **Free / CI-able now:** deterministic-arm regression, golden-set growth,
  scorer hardening, prompt extraction, the ledger schema. None of this calls a
  model. I can do all of it under current gates.
- **Gated (needs explicit paid-call approval):** any `bench.py` run with a real
  model in `models.json`. `bench.main` already hard-refuses non-deterministic
  arms without `OPENROUTER_API_KEY` (returns exit 2). `make bench` spends
  credits and is not a smoke test. The hillclimb *loop* (measure candidate vs
  baseline on live models) is the only part that spends money; it stays dark
  until you authorize a paid eval budget and say how much.

## Suggested first slice (all unpaid)

1. Extract the 3 prompts to `eval/prompts/*.v1.txt`; `_prompt()` loads them.
   Deterministic arm + existing 15 rows must stay byte-identical (regression:
   `python -m pytest` for bench coverage, deterministic arm only).
2. Add ~15 grounded + adversarial rows (incl. refusal/ungrounded-number cases)
   from real snapshots, hand-labeled.
3. Land the `hillclimb_log.jsonl` schema + a `--baseline`/`--candidate` digest
   helper, exercised on the **deterministic arm** so it's provable without spend.

When you authorize a paid budget, step 4 is the first real hillclimb pass over
the live `models.json` arms, logged to the ledger with the revert-on-regression
ratchet.

---
Does not change product runtime, `SCORING_MODE`, catalog, sources, or any
deploy. No paid call is made by anything described above until the gate is
explicitly lifted.
