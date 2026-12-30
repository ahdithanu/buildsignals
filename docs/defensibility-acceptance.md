# Current defensibility acceptance matrix

This is the current decision surface; historical release notes are dated evidence.
Product work starts from PR303 `d7161cc`; research work is a separate branch from
PR312 `3d96c6f`. Main `9141a01`, PR313 `867be18`, PR304 `d0484fc` are separate pins.
No acceptance transfers between their source trees or images.

| Gate | State for these new changes | Evidence/requirement |
| --- | --- | --- |
| Source baseline | CHECKED | Isolated product/research branches; existing dirty root preserved |
| Product implementation | LOCAL | Trust semantics and additive decision history implemented |
| Research implementation | LOCAL TESTED | 102 tests per Python mode; old protocol/results retained |
| Unit/integration/browser | LOCAL PASS; skips explicit | 780 frontend; 14 Chromium cases; final focused backend 86 passed/10 PostgreSQL skips per Python mode (overlapping); full backend 3,688 passed/165 skipped, 91.82% coverage against unchanged 85% floor |
| Restricted PostgreSQL/migration | LOCAL PASS | Eight cases, zero skips; migration/drift; second empty DB downgrade/reupgrade. Separately, ten existing PostgreSQL schema/retirement variants passed with zero skips (60 non-PG cases deselected) |
| New local API image | BOUNDED LOCAL PASS | `54d1879c` built from `88c921f`; 350 COPY files match; synthetic decision smoke normal/optimized; advisory scan zero known findings against DB dated 2026-12-29. No registry, frontend image or full native-vendor attestation |
| Hosted checks | VERIFY EXACT PR HEAD | This local matrix does not certify hosted status; use the draft PR checks for its current published head. Older green checks apply only to their heads |
| Source integrity | HOLD | 36 retained monthly capture receipts lack required DB hashes; row traversal not reached; no repair |
| Predictive validity | UNPROVEN | No qualified multifamily acquisition-outcome claim |
| Production registry/runtime/DB/recovery | OPEN | Requires separately authorized target-specific evidence |
| Customer workspace/recovery | OPEN | Named customer/environment acceptance required |
| Real-property facts/source rights | OPEN | Permitted cohort and independent evidence audit required |
| Customer research value | UNMEASURED | Existing matched-pair protocol; synthetic timings excluded |
| Commercial acceptance | UNMEASURED | Price hypothesis is not a sale, payment or renewal |

No production calls, source capture, customer provisioning, external communications,
publication, merge or deployment are authorized by a local PASS. Historical
operational grants remain consumed and cannot be reused. All customer information
and decision history remain tenant-private; no shared learning or aggregation.

The first broad backend run failed seven historical migration fixture expectations
(3,680 passed, 164 skipped); the explicit expectations were corrected without
removing assertions. Independent review also found and fixed a non-public-schema
history trigger bug; the final eight-case PostgreSQL run covers it. Superseded
proofs are retained as historical, not silently reused. Packaged-image probe
attempts initially hit existing password/email policy with a synthetic fixture;
changing only that fixture made both modes pass.

OpenAPI was regenerated from the application: independently generated parent has
217 paths and candidate 222. Exactly five paths were added, none changed/removed;
the large checked-file diff also reconciles the previously stale artifact.

## Publication dependency and browser gate

This product slice is reviewed against PR303 branch `codex/pilot-workflow-pr`
(`d7161cc`), not directly against main. Its schema and workflow services require
that dependency; neither PR is authorized for merge or deployment. The exact new
branch `codex/acquisition-decision-integrity` disables Vercel preview deployment.
Hosted CI retains all existing checks and adds an explicit 14-case decision-history
browser suite with zero retries and no authentication traces/video/automatic
screenshots. The two new cases also retain those privacy settings when discovered
by the default browser run. A fresh local rerun passed 14 cases with zero skips,
retries or flaky outcomes after these test/CI-only changes.
