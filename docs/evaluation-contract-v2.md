# Observed-activity evaluation contract v2

This research-only change resolves an inconsistent outcome-window description. It
adds no predictive validity, rent/vacancy model, production integration or new data.
Product implementation/release work remains on a separate branch.

## Versions and historical compatibility

The original `eval/replay/fixtures/dv_v0_evaluation_protocol.json` is byte-for-byte
unchanged. It specifies windows `k=1..H`, but its evaluation cutoff and historical
extractor use the earlier span `k=0..H-1`. The code does not claim to recover the
original author's intent. `legacy-implementation-v1` preserves that historical
implementation for reproduction; it is not proof of protocol compliance.

The new `dv_v0_evaluation_protocol_v2.json` records its original protocol hash,
version date and explicit **post-research clarification** status. It does not claim
that this clarification was predeclared before the historical results. Numerical
firing thresholds, sample floors and legacy tolerance meanings are unchanged.
Original research artifacts are not rewritten, and the Queens runner now refuses
to overwrite an existing result directory.

The single authoritative timing object is `outcome_contract`:

- An aware cutoff must be UTC midnight; intraday cutoffs are refused, not floored.
- `P=30` days and `H=3` windows are explicit and type checked.
- Windows are `[T+kP, T+(k+1)P)` for `k=0,1,2`.
- The first window includes T; the final endpoint `T+90d` is excluded.
- Outcome knowledge is read at `T+90d+reporting_lag_days`.
- The observed baseline is read as-of T; outcomes use the latest interpretation
  known as-of the outcome knowledge cutoff. Later corrections do not leak in.
- Exactly one source and methodology are pinned. Missing/ambiguous reader results,
  insufficient baseline sample and incomplete outcome horizon are omitted, not
  encoded as negative outcomes. An observed zero in an available window remains
  an observed zero. Source coverage is still a separate qualification requirement.
- Only `known_then` signals are eligible for v2 extraction. Metric helpers refuse
  unsupported knowledge modes rather than labeling them known-then.

New callers select v2 explicitly:

```python
protocol = load_protocol("eval/replay/fixtures/dv_v0_evaluation_protocol_v2.json")
version = contract_version(protocol)
outcomes = compute_sustained_outcomes(
    db, replay_run, baseline_params=pinned_baseline, horizon_windows=3,
    data_end=pinned_cohort_end, contract_version=version,
)
```

The existing extractor default and historical runners retain the legacy version
for compatibility. New v2 extraction, old reproduction and corpus qualification
are different claims. Replay manifests now also hash `dv_outcomes.py`,
`outcome_contract.py` and the retained-snapshot diagnostic; implementation drift
requires a new freeze rather than reusing a historical receipt.

## Metrics and unchanged tolerance semantics

| Metric | Numerator | Denominator |
| --- | --- | --- |
| Hit rate / fired precision | TP | TP + FP, fired/evaluable known-then cutoffs |
| False-discovery / reversion share | FP | TP + FP, the same fired denominator |
| Conventional false-positive rate | FP | FP + TN, all evaluable negative outcomes |

`false_positive_rate` remains a legacy alias for the false-discovery share. Its
numeric value and `false_positive_tolerance` acceptance meaning do not change.
The new `false_discovery_rate` field supplies the correct canonical name and
explicit denominator. Conventional FPR is a separate diagnostic and has **no
legacy acceptance tolerance**. Empty denominators produce null, not zero.

The bundle documents group sample sizes for subsequent outcome summaries,
confidence buckets and lead-time comparisons. Missing, undecidable,
reconstructed and unavailable observations do not become negative labels. These
are descriptive statistics; overlapping windows, sample dependence, source
coverage, temporal holdout and comparator acceptance still require qualification.

## Retained municipal-data verification

Two distinct read-only checks were executed against existing Columbus files:

1. The published PR #313 strict row verifier examined the 36 selected monthly
   shard/capture-receipt pairs. All old sidecar lineage hashes matched before and
   after. All 36 remained HOLD because the original capture receipts lack the
   required `database_sha256` field. The verifier refused before row traversal.
   Its generic `ROW_EVIDENCE_UNAVAILABLE` code is **not** a finding that every row
   is bad. No receipt field, payload, timestamp or hash was backfilled.
2. The retained unified snapshot was opened with SQLite `mode=ro` plus
   `PRAGMA query_only=ON`, rebound to v2 and replayed twice. Integrity and replay
   reproducibility passed. All 37 cutoffs remained `insufficient_history`, with
   zero eligible signal cutoffs. Corpus qualification remained
   `insufficient_depth`; evaluation remained `corpus_not_qualified` / HOLD.
   This diagnostic extracted no outcomes and made no validation claim.

The retrospective archive retains 10,110 observations. Historical event depth is
not historical BuildSignals knowledge; no qualification, capture latency, source
completeness or rights assertion was synthesized. New diagnostics use new output
directories; existing databases, receipts, protocol and research results remain
unchanged. PR #313's verifier is invoked separately from its own source revision,
not silently copied into this research branch.

## Tests and failure handling

Tests cover exact start/end bounds, day anchoring, reporting lag, an incomplete
horizon, late corrections, invalid version/type/horizon combinations, missing and
reconstructed evidence, unsupported knowledge modes, metric denominators and
legacy behavior. Existing replay, corpus-binding, manifest, baseline and snapshot
regressions also run in normal and optimized Python. Exact commands and raw logs
are retained in the private implementation qualification evidence, not published
operational receipts.

A duplicate diagnostic output path was refused; that refusal is retained. Initial
v2 diagnostic wording inherited a legacy limitation string; the final diagnostic
identifies v2 explicitly while retaining HOLD. Neither issue was resolved by
rewriting historical evidence or relaxing a test assertion.

## Rollback and release boundary

There is no database migration or product deployment in this research slice.
Legacy calls and original protocol bytes remain available. Rollback removes new
v2 exposure/call sites while retaining all new versioned evidence and old results;
it must not retroactively rewrite either protocol or historical metrics. A future
validation requires a newly frozen, source-qualified corpus, outcome-bound
receipts, chronological holdout and baseline/comparator acceptance. No production
calls, new source capture, source repair, merge or deployment are included. Draft
publication and hosted engineering checks are a separate acceptance layer.

## Draft publication dependency

This feature is reviewed against public PR304 branch
`eval/dv-v0-known-then-backtests` (`d0484fc`). Only the ten reviewed feature files
were transferred from the implementation branch; private PR312 ancestry and
private harness/operational receipts are excluded. All original protocol and
research-result bytes in the public dependency remain unchanged.

Fresh focused tests against the public dependency's fixtures passed 102 cases in
each Python mode. Hosted CI explicitly runs these tests and lints the changed
evaluation modules, while preserving the full suite and 85% coverage floor. A
bounded 35-minute backend job budget retains reporting headroom; secret scanning
retains every reachable HEAD ancestor and parent, existing scanner/config and
redaction. Exact research branch preview deployment is disabled before push.

Fresh prepublication audits identified inherited pypdf and es-toolkit advisories.
Only pypdf was pinned to 7.2.0 and the transitive es-toolkit lock updated to 1.54.0;
other direct dependency pins were retained. Fresh strict Python and production
npm audits then reported zero known findings; affected tests passed 160 backend
and 84 frontend cases (overlap with focused suites). Retained host test
environments are not an exact locked-dependency or image proof. Hosted results
must be checked against the published head; local results do not qualify the
production runtime or historical corpus.
