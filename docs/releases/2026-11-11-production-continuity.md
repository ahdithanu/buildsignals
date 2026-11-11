# Production Continuity Check

## Scope

November 11, 2026 UTC. Read-only AWS Scheduler/App Runner/CloudWatch and public
HTTP checks, plus GitHub PR state. No production mutations, task invocations,
database queries, deployments, migrations, paid-model calls or source activation.
Existing jobs were not paused for PR review. Release approval is separate from
keeping accepted ingestion running.

## Observations

- Production sign-in returned HTTP 200; App Runner `/health` returned HTTP 200.
  AWS reports the API service RUNNING. These are availability probes, not an
  authenticated customer-workflow acceptance.
- All 22 schedules in `buildsignals-ingestion` are ENABLED: 20 regional jobs plus
  separate Columbus production/demo jobs.
- Examined the newest log stream per cohort from the latest 50 streams in
  `/ecs/buildsignals-ingestion`: all 22 had a receipt dated November 10 or 11 UTC.
  Eighteen latest receipts were completed with zero failed rows; four were failed.
  Log status is not independent publisher-completeness, database/map acceptance,
  or proof of Scheduler provenance via ECS `startedBy`.
- Latest failures: Savannah commercial permits (RuntimeError), Miami-Dade narrow
  permits (ValueError), Dallas planning agendas (ValueError), Arlington issued
  permits (RuntimeError). Production receipts intentionally suppress detailed
  exception text. These failures must not be called healthy because their
  schedules are enabled. Fresh public verification is separate from identifying
  the exact historical failure cause.
- Completed examples: Ocala reconciled 61 seen/61 provider-after, zero inserts,
  updates or failed rows; Texas registrations reconciled 1,515 seen/provider-after,
  zero inserts/updates/failed; Columbus production and demo each reconciled
  52 before/seen/after with zero inserts/updates/failed. These are source-row/run
  metrics, not unique projects or new filing counts.

## Release State

PRs #271 and #272 are open and mergeable. All named CI checks passed; the optional
Cursor approval agent is neutral. PR #272 head `2a8153c` has 2,541 hosted backend
tests passed, 91.29% coverage, and 18 browser E2E tests passed. Local skips are not
used as hosted acceptance. Its Vercel deployment is a preview, not promotion.

PR #272 remains stacked on #271. No merge, deployment or new-source activation
was performed. The pending consolidated decision is whether to merge in dependency
order, release the reviewed ingestion worker and enable SF building ingestion
after fresh gates pass. NJ remains inactive pending the scoped production audit.
Do not treat that approval request as approval already granted.

## Next Actions

Bounded public `--verify` probes in the isolated integration worktree used a local
SQLite configuration and blank OpenRouter key, with no ingestion/production DB
access. Results:

| Source | Current public probe | Limit |
| --- | --- | --- |
| Savannah | Provider count32,40 canary validations,zero failed | Does not identify production quarantine/lock/run failure |
| Miami-Dade narrow | Count and layer metadata both return HTTP200 with ArcGIS error404: `Service Wasd/Permits_4_v1/MapServer not found` | Missing published service; no replacement endpoint or current field schema verified |
| Dallas planning | Latest publisher timestamp650.7hours old vs336-hour SLA | Preserve freshness gate |
| Arlington issued | Duplicate normalized source_record_id in canary sample | Preserve identity validation; do not change stored identities without audit |

Current public symptoms are not retroactive proof of the precise historical
production failures. Canary validations can span multiple probes and are not
unique inventoried records. Sandbox DNS failures were distinguished from the
network-approved public probes; no restriction was bypassed.
Miami follow-up used exactly two public requests and fetched zero records.
Do not guess a replacement URL or change the query predicate when the service
itself is missing. Qualify a publisher-supported replacement first.
Arlington's diagnostic duplicate check is within an individual sample, not a
simple overlap between main/freshness probes. Its configured identity is
FOLDERYEAR-FOLDERSEQUENCE-FOLDERTYPE. Whether colliding rows are identical,
permit versions or distinct records is unverified. Changing that key could alter
stored identity and is not an evidence-backed quick fix.

Continue diagnosing failures with bounded, read-only verification. Preserve
freshness, access and quarantine protections; never force reactivation simply to
make the status green. Keep accepted production schedules unchanged. Record exact
failure evidence and any safe fix before requesting a scoped worker release.
Current tenant inventory, current parcel availability and end-to-end map behavior
were not remeasured in this check.
