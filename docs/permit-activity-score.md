# Permit Activity Score

## Task Packet And Decision

Owner request: give users a shareable score where stored permit data exists,
instead of depending on the incomplete Tampa/Ocala metro research integration.
Local implementation only; no publication, merge, deployment, captures, production
tasks, ingestion/settings changes or paid calls. Cherry Hill remains DRAFT.

Base: released recovery main cdd7ee4, isolated codex/permit-activity-score.
Do not port unpublished Wake/retail histories or change the annual reference.
Parent owns backend, integration and receipts. A separate frontend writer owns
the new panel/client/tests only; independent review follows integration.

### Contract

Authenticated GET /v1/permit-activity-scores?state=FL&limit=25&offset=0.
State is optional; valid US/DC codes and __unknown__ use existing coverage rules.
Limit 1..100, offset 0..100000. Read-only/no-store; existing strict reader roles
and demo endpoint policy apply. No source identifiers, URLs, names, raw records,
owner/contact data or internal operational state in responses or copied text.

Response: model_version="permit-recency-v1", measured_at, window_start,
window_days=180, state (nullable), limit, offset, next_offset (nullable),
previous_offset (nullable), items[]. Each item has state, jurisdiction, total,
dated, recent, undated, future_dated, score (nullable 0..100),
status (available | missing_dates | unknown_geography).

Rows aggregate all current tenant-scoped permit-table records, including those
without coordinates, by normalized stored state and declared jurisdiction.
Context-only sources are excluded. A missing/null or Boolean-false context flag
is accepted; other types fail closed consistently across SQLite/PostgreSQL.
Historical records from now-disabled sources
remain evidence; active/retired record rules still apply. Permit-table filings
can include licenses or alterations and are not unique projects or openings.
No postal-city-to-metro inference or silent city/metro substitution.

Score = round(100 * recent / dated, 1). Dated means non-null filed_at <= measured_at.
Recent means window_start <= filed_at <= measured_at. Undated and future dates
are excluded from that denominator and reported separately. No ingestion,
collection, status, approval or issue date substitutes for a filing date. With
no dated records, or missing/invalid state or jurisdiction, score is null, not 0.
Ordinary one-decimal rounding can produce zero for a tiny positive percentage;
the UI/copy labels that case '<0.1 / 100' and preserves the exact counts. Genuine
zero recent filings remain '0 / 100'. ASCII whitespace and nonbreaking spaces
are normalized at field edges; empty jurisdiction names remain unknown.

This is a descriptive recency percentage of retained inventory, not investment
quality, appreciation, market momentum, city completeness or a peer ranking.
Changing capture windows/source mix can change it without real market change.
Small samples are shown with their exact denominator, not disguised confidence.
Measured_at is query time, not proof of publisher freshness. Existing annual
research weights/labels stay unchanged. Remove the misleading null '/ 1' suffix.

### Acceptance

Tests before implementation: date boundaries, all-undated vs genuine zero,
future exclusion, inactive/retired rows, context-only source exclusion,
tenant/source-org fencing, unknown geography, case/whitespace grouping,
pagination beyond 100 records, bounded SQL query count, auth/cache/input errors.
Frontend: actual API contract; all-state/state filtering and pagination reset;
auth/org/role isolation; no stale rows while changing scope; load/error/retry;
clipboard success/failure and exact copied limitations; mobile layout/keyboard.
Actual local API browser proof uses synthetic records, not production coverage.
Run focused and broader backend/frontend/type/build/lint tests, independent
review and a local checkpoint. Record skips honestly. No DB migration required.

## Verification

Local runtime checkpoints: backend cd48aa0 and frontend/harness c1b109e.
New backend23passed; focused investment/reference/coverage/score136passed;
actual restricted-role PostgreSQL14passed (source flag matrix, date aggregation,
read-only and cross-tenant isolation). Context=true mutation was caught and
restored. Independent review's findings were fixed and final re-review is clear.

Frontend640passed/87files; app plus selected E2E TypeScript checks, scoped ESLint,
Ruff app/scripts/tests, build, whitespace and staged Gitleaks passed. Initial
standalone E2E tsc attempts lacked project aliases/Node types; the successful
check uses the existing tsconfig plus Node types, not relaxed assertions.
Final fresh Chrome3passed44.5s: desktop/mobile filing scores plus the existing
annual-reference journey (both viewport sizes). Actual local API/350 synthetic
CSV-ingested records, clipboard keyboard/share text, unmapped Ohio counts, filters,
reload/503 retry, no external requests/business writes and no horizontal overflow.
Screenshots inspected; synthetic local evidence is not live coverage.

The initial full backend run passed3386/skipped131 in739.48s before the final
review corrections. Final frozen-runtime full rerun:3397passed/140skipped in570.00s,
zero failures/errors. DB-gated skips are not passes; the relevant14 real-PG checks
were run separately as recorded above. No new coverage percentage. Local
Python3.12.5/Node26.8.1; hosted Python3.11/Node22 acceptance unverified.
Existing Zod annotation/large-bundle warnings and the schema-drift geography-type
SAWarning are disclosed, not suppressed. No schema drift/new migration. Test
PostgreSQL container/volumes removed and owned62630/8191/8192 ports clear.

Security: existing strict reader roles, tenant/source fence and demo endpoint
policy retained; only aggregate outputs/copy text, no raw/source/owner identifiers.
Accessibility: labels, keyboard copy, bounded buttons and responsive layout tested;
not a full WCAG/screen-reader audit. Error handling: explicit retry and no stale
cross-scope rows; generic error bodies. Observability uses existing HTTP logging,
not new provider calls or raw-data logs. Performance: one bounded-result aggregate,
not a production-volume latency/load benchmark. Statistical scope is an exact
descriptive percentage with explicit missingness, not calibrated investment value.
Rollback is code-only; no migration, new dependency or data repair.

No publication, merge, deployment, source capture/intake/activation, production
task/data/schedule/access changes or paid calls. Production Tampa availability
and current geographic counts were not measured by this slice. Cherry Hill stays
DRAFT/UNSENT. New publication/release requires applicable owner approval.
