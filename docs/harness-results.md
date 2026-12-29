# Public records verifier: measured results

Scope: **VERIFIER ONLY**, branch `feat/public-records-verifier`. No queue, database
migration or persistent worker system was added. All inputs used for these results
are synthetic municipal data. No production access, live source capture, merge,
deployment or paid service was used.

## Evidence labels

- **Measured:** executed test counts, CLI exit codes, wall/CPU times, worker task
  distribution, record counts and report digests in the linked raw logs.
- **Checked:** source/manifest/configuration hashes, code paths and exact source-row
  joins; these establish consistency with supplied evidence.
- **Inferred:** existing database coordination is sufficient for this initial scope.
  These measurements do not justify a new queue or establish production throughput.
- **Assumed:** the operator supplies the intended frozen source export and truthful
  source-total evidence. Hashes and public URLs cannot authenticate that assumption.

## Final validation

Raw `.log.gz` artifacts are losslessly compressed to preserve exact pytest output,
including trailing whitespace. [Log hashes](harness-results/public-records-verifier/raw-log-manifest.json)
record both compressed and decompressed SHA-256 values; use `gzip -dc FILE.log.gz`
to read them. This avoids whitespace-formatting tools rewriting evidence.

| Check | Actual result | Evidence |
|---|---|---|
| Focused integration/regression suite, normal Python | 434 passed, zero skips; 41.90 s | [Raw log](harness-results/public-records-verifier/tests-normal.log.gz) |
| Same suite, optimized Python | 434 passed, zero skips; 41.88 s | [Raw log](harness-results/public-records-verifier/tests-optimized.log.gz) |
| Ruff on changed Python files | Passed | [Raw log](harness-results/public-records-verifier/lint.log.gz) |
| Actual CLI, valid three-record batch | Exit 0, PASS, three accepted | [Input](harness-results/public-records-verifier/cli-input.json), [report](harness-results/public-records-verifier/cli-pass-report.json), [stdout](harness-results/public-records-verifier/cli-pass.log.gz) |
| Actual CLI, source count changes from 3 to 4 | Exit 2, HOLD, zero accepted | [Input](harness-results/public-records-verifier/cli-unreconciled-input.json), [report](harness-results/public-records-verifier/cli-hold-report.json), [stdout](harness-results/public-records-verifier/cli-hold.log.gz) |

The 16-file suite includes the verifier, CLI, independent adversarial review,
Columbus preflight/capture/audit/unification, snapshot-bound replay, existing
normalization/ingestion/catalog behavior, corpus qualification and underwriting.
Existing assertions were retained. Optimized pytest reports its standard warning
about assertions outside rewritten test modules; new verifier guards use explicit
checks. Existing dependency deprecation warnings remain in the logs.

Deliberately bad records cover missing fields and identities; boolean/non-scalar
IDs; forged raw hashes; changed canonical values with unchanged counts; omitted,
extra and duplicate outputs; conflicting IDs; unsafe links; incomplete pagination;
missing/changed totals; ambiguous mappings; regex transforms refused before execution;
wrong organization/source/scope; corrupted prepared fingerprints; changed capture
artifacts; legacy hashless receipts; symlinks; resource limits and changed receipt
identity. Independent tests also assert pure verification makes no I/O calls and
snapshot rejection creates no output artifacts.

## One versus five verifier processes

**Measured**, not a queue test. Both modes process the identical 20 batches of
100 source-row occurrences: **2,000 occurrences per trial**. Three trials per mode,
with process startup included in wall time. Every batch is dispatched once per trial;
ordered input and complete report digests match across all trials and both modes.
The five-process trials each observed five processes executing tasks.

| Metric, per trial except median time | 1 process | 5 processes |
|---|---:|---:|
| Median wall time, including startup | 0.157760 s | 0.147807 s |
| PASS / HOLD batches | 14 / 6 | 14 / 6 |
| Accepted output records | 1,398 | 1,398 |
| Rejected source rows | 2 | 2 |
| Duplicate source occurrences | 2 | 2 |
| Held candidate rows, not accepted | 598 | 598 |
| Rejected output rows | 4 | 4 |
| Filtered rows | 0 | 0 |
| Attempted network operations during verifier execution | 0 | 0 |
| Monetary cost | Not measured | Not measured |

Accounting: **1,398 accepted + 2 rejected + 2 duplicates + 598 held candidates =
2,000 input occurrences**. Rejected output rows are a separate ledger and overlap
held candidates; do not add them to source-row totals. Repetitions are not additional
unique coverage. Small startup-dominated timing differences are not evidence of a
production speedup. CPU times and task distributions are in the raw JSON.

- [Final benchmark JSON](harness-results/public-records-verifier/benchmark.json)
- [Final benchmark stdout](harness-results/public-records-verifier/benchmark.log.gz)
- Input SHA-256: `325f3032cddf32781cb36b17a63d58de8f43ee38c6804d71a3c706ced0ee4781`
- Python: `3.12.5`; platform: `macOS-26.6.2-arm64-arm-64bit`.
- The JSON pins benchmark/core/schema/normalization source files and checks they
  remain unchanged after comparison. Network hooks cover verifier execution after
  imports, not operating-system process startup. Host billing is unavailable;
  monetary cost is explicitly null, not invented as zero.

## Interface and acceptance rules (checked)

`VerificationBatch` is a strict, versioned Pydantic contract. Its manifest binds
organization/source/type, public source URL, scope, fixed capture time, before/after
source counts and pagination completion. It carries explicit mappings/defaults,
required fields, source payloads with canonical JSON hashes and row locators, and
candidate normalized outputs. Exact string/integer source IDs are supported; integer
zero is valid. Float, boolean and structured IDs are refused.

`verify_batch` reuses the existing normalizers, with date guards evaluated at the
supplied capture time. Receipts contain verifier version, manifest and normalization
configuration hashes, per-source-row fates, per-output rejection reasons and counts.
Any HOLD clears `accepted_records`. Valid rows in a held batch are **candidates**,
not accepted data. Exact duplicates point to their canonical row. Source totals
refer to input occurrences; no arbitrary filters or guessed unchanged/update
classification are supported in v1 (`filtered` is always zero).

The generic verifier supports permit, parcel and planning normalization. The local
SQLite adapter initially supports the bounded Columbus permit-record shards. It
requires a pinned database hash, exact tenant/source/run/mapping/raw/canonical joins,
prepared fingerprints, canonical values and reconciled counts. SQLite decimal scale
is restored only after strict numeric equality; changed numeric values remain HOLD.
Legacy count-only audits can still report `audit_passed`; **acceptance additionally
requires row-level PASS**. Audit CLI returns exit 2 on HOLD, and unification refuses
before creating a database or sidecar. Existing snapshot and predictive-qualification
gates remain separate.

Examples, from repository root (use a local environment with project dependencies):

```sh
python -m scripts.verify_public_records_batch --input batch.json --report report.json
python -m scripts.benchmark_public_records_verifier --output comparison.json
```

Reports are written exclusively; an existing receipt is never overwritten. There
are no HTTP probes or automatic source downloads. Generic input is capped at 16 MB,
10,000 rows and JSON depth 24. The shard adapter requires regular bounded SQLite
artifacts (256 MiB maximum), at most 1,000 raw/canonical records and 256 mappings.
Ancestor symlinks are refused and final CLI input opens use `O_NOFOLLOW`; this does
not claim complete protection against malicious parent-directory replacement.
No hard CPU deadline is claimed.

## What failed and was fixed

1. The default `.venv` pytest command stalled before collection while importing
   JWT/cryptography and was interrupted. Tests ran with an existing retained test
   environment; no packages were installed. [Initial log](harness-results/public-records-verifier/environment-initial-pytest.log.gz).
2. Early broad regression had 396 passes and two snapshot failures: direct local
   intake receipts lacked the newly required database hash. The receipt producer now
   adds a streamed hash without making another source request. [Initial raw test log](harness-results/public-records-verifier/tests-initial-normal.log.gz).
3. A later bound check changed the legacy missing-file rejection message. The code
   now preserves that rejection path and its original assertion. [Pre-final normal log](harness-results/public-records-verifier/pre-final-tests-normal.log.gz), [optimized log](harness-results/public-records-verifier/pre-final-tests-optimized.log.gz).
4. Review exposed boolean IDs accepted as strings and pure receipts reusable across
   manifests. Both were fixed and tested before final runs. Prepared-record mapping
   order and SQLite decimal scale were also made faithful to stored evidence.

`initial-*` and `pre-final-*` benchmark artifacts are historical development runs,
not current qualification. They are retained rather than silently replaced.

## Still unproven

Source authenticity, live link availability, official coverage/completeness,
historical availability, source rights, property accuracy, predictive signal
validity, production rollout and customer value were **not tested**. Existing
source admission flags remain false. No real corpus was requalified or rewritten.

Worker killing, stale queue submissions, retry exhaustion and spending-cap tests
were **not run** because this is VERIFIER ONLY and adds no queue. The process
comparison proves deterministic verification of this fixture, not reliability of
a five-worker ingestion system. Existing worker deadlines, spending controls and
production PostgreSQL contention remain separate work.

## Standalone publication requalification

The original receipts above remain dated local evidence, not a claim that all files
are byte-identical after rebasing. The standalone candidate was applied to public
`main` at `9141a0137f3262b1610a1967b5de2269a150ed98`. Upstream historical-intake
helpers and behavior were preserved; that file differs from the original source
closure. The same 434 targeted tests passed freshly in both Python modes (42.05 s
and 41.82 s), zero skips. An overlapping 154-test coverage run measured 93% across
the new schema, batch verifier and shard verifier. These are local macOS/Python3.12
results; hosted Linux/Python3.11/PostgreSQL acceptance is separate.

[Fresh publication qualification and source hashes](harness-results/public-records-verifier/publication/qualification.json)
records the rebase and links lossless raw logs. Historical evidence files are
retained unchanged. Only this exact feature branch has automatic Vercel deployment
disabled; no deployment workflow was invoked.

## Hosted failure remediation for draft PR #313

The first hosted run stopped on an es-toolkit production advisory, inconsistent
SQLAlchemy direct/runtime pins and the secret scanner's broader all-ref history.
A strict Python audit during remediation also found an advisory in pypdf6.21.4.
The npm lock now selects es-toolkit1.54.0; SQLAlchemy runtime2.1.10 matches the
direct pin; pypdf direct/runtime pins are7.2.0. No advisory ignore, secret allowlist,
test assertion, audit threshold or coverage floor was relaxed.

Measured locally after the dependency updates:666 frontend tests passed; lint had
zero errors and20 existing warnings; typecheck/build passed. With the actual updated
pypdf/SQLAlchemy pair,146 targeted PDF/planning/verifier tests passed in each Python
mode, zero skips. Strict audits found zero known findings across52 resolved Python
packages and the production npm graph. Host and Alpine/Python3.11 resolution matched
the locked versions. These results supplement, not replace, earlier434-test runs.

Secret scanning now explicitly traverses all commits reachable from HEAD, including
all parents, while preserving full checkout, scanner8.21.2, config and redaction.
Six actual-scanner controls passed, including current, deleted-ancestor and second-
parent secrets. The initial hosted100 findings were not individually attributed;
this does not classify them as harmless or establish credential validity.

[Remediation qualification and raw logs](harness-results/public-records-verifier/publication/remediation/qualification.json)
records exact source hashes and limits. [Draft PR #313](https://github.com/ahdithanu/buildsignals/pull/313)
provides subsequent hosted Linux/PostgreSQL/full-suite acceptance; the local evidence
does not imply those checks have passed. No production or source capture occurred.

## Backend hosted job budget

The remediation-head backend job was cancelled by GitHub at its25-minute limit
after the test progress reached99%. It did not produce a terminal test count or
coverage result, and is **not accepted as a pass**. The other five checks, including
the AMD64 image, passed on that head. The backend job budget alone is raised to35
minutes to allow the complete suite and coverage report to finish. Test commands,
assertions, the85% coverage floor, PostgreSQL guards and all other job budgets
are unchanged. [Cancelled-run evidence](harness-results/public-records-verifier/publication/timeout/observation.json)
records the incomplete result; the next hosted run must independently pass.
