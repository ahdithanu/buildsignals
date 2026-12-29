# Pilot workflow checklist audit

Current publication: [ready-for-review PR #303](https://github.com/ahdithanu/buildsignals/pull/303),
head `a95495bc50dfc67646bfa19fa10e4fe2d9fff662`, base `565cca2`.
Four commits and 122 changed files in the complete PR; this publication added exactly
two remediation commits changing 12 files. All six hosted CI checks passed on the
new head. The PR is open, ready, mergeable and clean; auto-merge is off. No merge
or deployment was performed.

December29 custodian/binding follow-up is locally qualified:230 groups pass per mode,
zero skips;194 unsafe views refused per mode. Private credential custody and typed
binding compilation are implemented; all previous evidence remains immutable. The
installed-driver proof uses an owned fake TLS protocol endpoint, not a real DB task.
Actual production access/TLS/ACL, fresh operational pins and release remain HOLD.
No publication, production/ECR call, hosted check, merge or deployment ran. See the
private [custodian/binding review](../.worktrees/pr303-production-preflight-local/docs/pr303-observer-custodian-bindings-review.md).

December29 guarded-runner follow-up is locally qualified:141 groups pass per mode,
zero skips,171 unsafe views refused per mode; all historical receipts remain intact.
The local executor/source gate is closed; actual DB/TLS/observer access and publication
interoperability remain unqualified. No production call, task, publication, hosted
check, merge or deployment ran. See the private [runner review](../.worktrees/pr303-production-preflight-local/docs/pr303-producer-publication-db-runner-review.md).

December29 local follow-up: one private NONEXEC producer-publication/DB-preflight
packet now binds the prepared 21-blob upload graph and separate one-task/write/read
scopes. 99 normal + 99 optimized groups pass with zero skips; independent review
refuses 121 unsafe packet variants per mode and preserves all 54 historical receipts.
No hosted check, operational call or publication ran. Actual DB/TLS/session-observer
bindings and the guarded executor remain HOLD. See the private
[combined review](../.worktrees/pr303-production-preflight-local/docs/pr303-producer-publication-db-preflight-review.md).

December29 private operational follow-up completed14of17approved reads and consumed
the18thgrant. The family-only request was accepted, both referenced manifest/config
digests matched, scheduler target matched, task page was empty and initial/final
configured pins were equal. No running-byte/worker-health or rollback readiness
claim follows. A dedicated local producer and synthetic logical recovery rehearsal
are now qualified; production DB/registry/task/recovery/customer gates remain open.
See the private [local acceptance review](../.worktrees/pr303-production-preflight-local/docs/pr303-db-recovery-local-acceptance-review.md).
No hosted checks were rerun and nothing was merged or deployed for these helpers.

The new hosted backend passed 3,726 tests with zero skips, 92.02% coverage and six
separate guarded PostgreSQL cases. Frontend 755/99 files and all browser steps
passed; dedicated pilot 17 passed without retries, while default 32 passed/25
existing opt-in skips remain disclosed. All 53 installed application versions
match the qualified local image. GitHub's synthetic merge tree equals the
published head's source tree. No correction commit or CI restart was needed.

The Cursor router is neutral because its weekly quota prevented the review agent
from starting. No automated or human approval is claimed. Current deployment
records are empty and exact-branch Vercel deployment remains disabled. Native
vendor coverage, Render prerequisites, fresh production bindings and separate
release approvals remain open. Private publication receipts and harness files
were excluded from the source publication.

## Completed engineering/publication gates

| Checklist item | Result |
| --- | --- |
| Workspace/onboarding | Register-first shared-workspace membership, switching and role/tenant tests passed; new workspaces start private and empty |
| CSV property intake | Preview, identity dedupe/conflicts, row errors, new-only import, reload and source export passed |
| Saved research buy box | State/county/unit criteria, version-safe changes and fit/excluded/unknown explanations passed |
| Unified evidence | Source associations, competing assertions, missing facts, withdrawal history and bound export passed |
| Property review queue | Shared save/dismiss/follow-up/unreviewed states, notes/date, persistence and concurrent-save controls passed |
| Property brief | Read-only coherent fit/evidence/review/nextsteps, source-bearing Markdown/JSON and stale-export rejection passed |
| Underwriting | Kernel source unchanged; saved deals, assumptions and outputs preserved in API/browser/PostgreSQL regressions |
| Standalone publication | Fresh main base; no unrelated PR ancestry; private handoffs/receipts/local acceptance docs excluded |
| Hosted validation | Backend, frontend, browser, image, pre-commit and secret checks all successful on a95495b |
| Deployment boundary | Exact Vercel branch disabled; AWS workflow remains manual-only; GitHub deployment observations empty |

## Exact hosted evidence

- Complete backend: **3,726 passed, zero skips**, 624 warnings, 92.02% coverage,
  1065.19 seconds. Explicit guarded pilot PostgreSQL gate: **6 passed**, zero skips, 9.96 seconds.
- Frontend: **755 passed**, 99 files; lint, typecheck, build, browser-policy and
  runtime dependency-audit gates passed.
- Browser: dedicated pilot **17 passed with zero retries**. Default browser batch:
  **32 passed / 25 existing opt-in skips**. Specialized offline suites passed.
  These counts overlap and must not be summed as unique coverage.
- Image build, Python dependency audit, pre-commit and secret scanning passed.
  A test-image build is not a qualified release-image/runtime attestation.

## Resolved during publication

First head363e252 had five green checks but failed three historical PostgreSQL
fixture assertions; 3,722 other backend tests passed. Default reflection included
visible current PUBLIC tables alongside the fixture's private historical schema.

The one-file correction scopes historical reflection to its owned schema and
requires every expected historical table there. All 34 prior assertions and all
10 existing test functions remain unchanged; the new regression also rejects a
missing private table despite a PUBLIC fallback, and a private later-era table.

A current-PUBLIC-head local PostgreSQL/SQLite compatibility run passed **70 tests,
zero skips** before publishing the correction. Its owned database was removed.
The corrected head then passed all fresh hosted checks. No test/advisory exception,
assertion removal, force push or manual CI rerun was used.

## Still open — not established by this PR

| Remaining gate | Required evidence/work |
| --- | --- |
| Intended customer | Provision/qualify the intended workspace and its 25-property cohort; verify recovery delivery, member access and revocation behavior in the approved environment |
| Invitations | Current flow adds already-registered users; emailed invitations are not implemented |
| Buyer criteria | Qualify the buyer's actual criteria; asset type and other unsupported facts still require manual validation |
| Real data and rights | Confirm customer/source-use permissions, property/source matching and stated geography/freshness; synthetic tests prove no market coverage |
| Permit/loan evidence | These remain not connected; no inferred activity, ownership certainty or maturity data. PR #302 is separate, unmerged and not a dependency or released integration |
| Weekly pilot workflow | Owner assignment and real customer weekly-review acceptance remain open; no automated reminder or outreach is sent |
| Exact release/production | Candidate b15/OCI47e0 remains separate from observed API90db/worker367b; their referenced manifest/config digests are narrowly verified. Dedicated producer local config4a38/OCIc840/archive7e15 and packaged collection + synthetic logical recovery pass. Producer registry/task/DB role-network-TLS/remote reconciliation, actual backup/rollback, native/vendor/static/Render and customer journey remain open. No running-byte or release eligibility claim |
| Buyer outcomes | Measure baseline versus assisted research on five properties, deliver four weekly reviews and collect renewal feedback |

No source capture, paid service or production intake/repair was performed by the
source publication above; separately approved bounded diagnostics are recorded here. Existing images and consumed grants do not transfer. Local and
hosted acceptance are separate from production readiness and commercial proof.

## Historical early operational follow-up (not release authority)

The four approved management-metadata reads completed and their grant is consumed;
image references were retained only as hashes, so that first pass did not establish a repository/digest.
A separate approved selector diagnostic observed container worker and a configured
immutable reference. A separately approved one-call ECR verification retrieved a
Docker v2 manifest matching that digest. Both grants are consumed; no old grant
may be replayed. No config/layer bytes were fetched and no platform/live workload/
candidate-deployment proof follows. Container selection remains an explicit
review decision. No further production read is authorized.

The exact local API archive was reconstructed against source and installed files;
it is not proof of deployed bytes. Docker daemon inspection was unavailable during that earlier follow-up.
The latest local runner reviews and private receipts are retained outside the
publication tree. Further strict-schema hardening and native provenance follow-up
are local work, not a new hosted check, production observation or release claim.

The current hosted numbers above are bound to the remediation publication receipt
for a95495b (backend1,065.19s); the 83156bf ready-for-review section below is explicitly
historical. No hosted checks were rerun for private operational helpers.

## Ready-for-review update (historical `83156bf`)

PR #303 was marked ready on unchanged head83156bf. Six CI checks remain successful.
Both independent backend and UI re-reviews passed with no blockers. There are no
inline findings, requested changes, issue comments or review entries.

The additional Cursor approval-router check completed **neutral**: its agent
could not start because the provider weekly usage limit was reached. No credits
were purchased or plan upgraded. No automated approval, Bugbot/SecurityAgent or
human-review coverage is claimed. This limitation is separate from the six
successful CI gates. All checks are terminal; fresh deployment observations are
empty. Source, head and hosted CI results are unchanged; no push or CI rerun.
