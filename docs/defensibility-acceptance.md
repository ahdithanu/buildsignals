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
| Unit/integration/browser | PARTIAL; full backend running | 780 frontend; 14 Chromium cases; 131 targeted backend per Python mode (overlapping) |
| Restricted PostgreSQL/migration | LOCAL PASS | Seven cases, zero skips; migration/drift; second empty DB downgrade/reupgrade |
| New exact image | NOT QUALIFIED | Earlier image attestations do not transfer to changed source |
| Hosted checks | NOT RUN | New changes are not published; older green checks apply only to older heads |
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
