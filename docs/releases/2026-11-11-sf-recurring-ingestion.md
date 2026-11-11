# SF Recurring Ingestion: Approved Staged Release

## Current State

Production collection, manual replay and read-only provenance/graph audit passed:
**6,711 distinct source records**, all linked to raw evidence and permit graph
entities. Replay inserted/updated zero rows. SF has **zero coordinates/map points**;
this does not complete the actionable-map or parcel workflow. All23 schedules
remain enabled; the previous22 jobs and their IAM permissions were preserved.

November11,2026. User approved merge271then272, reviewed worker release and SF
activation after fresh gates. No migrations, paid upgrades, NJ activation,
historical repair or recovery of quarantined sources. Existing jobs stay enabled.

PR271 merged9980e062a4665be3907f2a783071c88ffff36a16; PR272 retargeted to main,
then merged24d3c97d88dd80886f93ef7296ad087cf682ff8c. Main's tree equals tested
2a8153c. Hosted2,541backendpassed/91.29%coverage,18browserE2Epassed. Fresh local
provisioner/worker/checkpoint/Ocala guard suite:94passed in0.96s.
Post-merge main CI43104819499 passed2,541tests/91.29%coverage in969.35seconds;
main frontend/security/OpenAPI/pre-commit passed too.

Existing CodeBuild build3b59f8f2-83cc-4aa7-becb-4699233b2ba6 succeeded using a
tracked-file2a8153c source archive and unique worker-2a8153c tag. No latest rewrite.
Immutable digest:
`sha256:bcfa42013f6c22a706660f7dbab3ee573da49693f3ae4acbc8aa24df7a78452a`.
Worker codeSHA256:
`5b0aac770e0f074542aaf10aeeecba07277fab307f71f7927dd1645cd55d076b`.
API auto-deployfalse; API image remains investment-private-3a814ee and health200.
No migration/API deployment workflow invoked. Full release details also live in
the isolated `.worktrees/requested-market-release` worktree's same receipt path.

Fresh local and exact-image worker-network SF verification:6,711 provider rows,
13validations,zero failed. Primary addresses,31-day changed-row window,
data_loaded_at/record_id keyset,explicit projection and36-hour freshness gate
retained. This is not a new-filings window. Worker-network preflight task
656d96f3be4f4a8eb979769e29e6c8fa STOPPED/exit0:explicit tenant PostgreSQL READ ONLY
transaction found0registrations matching the reviewed SF key/dataset ID; its
stored_before0 refers only to that scope, not a historical SF-data audit. No
matching legacyURL migration was needed.
Template secret references, execution role, CPU/memory/network match accepted
Texas worker; no secrets or raw records printed.

SF-only verified receipt provisioned
`region-san_francisco_ca_building_permits_primary_a-d90cb866`, daily, task revision1.
All23 schedules ENABLED; previous22unchanged. Actual task
0b76fbc5dc1841b3bc61f03dc4fb5d3d started21:47:03UTC, startedBy
`chronos-schedule/region-san_francisc`, matching immutable image digest.
The initial collection was followed through to the terminal receipt below.
Read-only progress task3df0feaa9582466db3ab3fafe23bfb02 exited0:21:54:05UTC,
1,638stored/seen/inserted,zero failed,running heartbeat. This is partial inventory.
The local AWS waiter exhausted attempts without stopping the underlying task.
Reconciliation,replay and tenant-scoped read-only audit results are below.
A manual replay must not be called another Scheduler
invocation even though worker run labels say scheduled.

SF map limitation: reviewed source projection/mappings contain no coordinates.
Collection/graph acceptance is not map-point coverage; audit actual counts and
qualify geocoding/parcel matching separately. No invented coordinates or additional
publisher fields were introduced during release acceptance.

Scheduled collection subsequently passed atapproximately22:16UTC:task
0b76fbc5dc1841b3bc61f03dc4fb5d3d containerexit0,statuscompleted,
provider_before6,711/seen6,711/provider_after6,711,inserted6,711/updated0/failed0,
stored6,711. One run:e0664b5d-b68b-423e-9ec7-44bae8214cb8. These are source rows,
not unique projects or newly filed permits. ECS STOPPED/exit0 at22:16:47UTC.

Manual replay taskae876c1bdf284bd0b437ee934dcb4b00,startedBy sf-manual-replay,
STOPPED/exit0 at22:29:50UTC. Same profile/image; run
e833b1a4-a655-4965-82e9-86cf5058e0db reconciled6,711before/seen/after,
zero inserts/updates/failures,stored6,711. This is not another daily invocation.
Both database runs are labelled scheduled by the worker; ECS provenance
distinguishes manual replay. Terminal keyset checkpoints are valid, not failures.

Read-only audit taskff1945d7f9d2408fa20e4c1e74608325,taskdefinition
buildsignals-sf-release-check:2,returned audit_passed/containerexit0. PostgreSQL
READ ONLY preceded queries, with explicit tenant/RLS scope and scheduled run ID.
Counts:6,711 active/distinct canonical rows,6,711 latest raw-evidence links with
source URL,6,711 raw snapshots,6,711 source-scoped permit graph entities and
6,711 canonical records joined through GraphEntityLink to their permit entity.
Coordinates0; SF map-service first-page rows0. Map rendering was not accepted.
The versioned audit task definition retains the executable; no private temporary
file is required to inspect it. Audit bodySHA256:
dbca5083f711d10848032a02c15b0bd3c9ce4f5c41d71536746ff27c6ee691d3.
Registered image/worker bytes/data.sf.gov allowlist reverified;all23schedules
enabled and no regional target missing IAM RunTask permission.

Next: a separate bounded SF geocoding/parcel-matching and production map change.
Existing geocoding is hard-gated to Columbus/demo; PermitGeocode alone does not
feed the production map. Preserve source coordinates/evidence, derived estimate
labels,address hashes,tenant isolation and demo gates. No geocoder transmission,
derived production-data writes,API/map release or NJ activation occurred here.

Rollback for failed SF acceptance: disable only the new named SF schedule,
preserving other22jobs and prior IAM task grants. Retain versioned image/task
and evidence; no deletion/identity rewrite/quarantine reset. Existing Savannah,
Miami-Dade,Dallas planning and Arlington issued failures remain separate.
