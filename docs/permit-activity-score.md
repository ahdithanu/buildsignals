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

Pending. This document is a task contract, not an acceptance or live-score claim.
