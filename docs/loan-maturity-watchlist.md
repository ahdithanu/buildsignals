# Loan Maturity Watchlist

The watchlist at `/loan-maturities` stores manually entered or CSV-imported loan
research. It does not fetch live loan data or estimate seller intent. Its records
are separate from deal assumptions, underwriting outputs, grades and verdicts.
Off-market leads do not require a deal; a loan can optionally reference an active
deal in the same workspace. Multiple loans may share a parcel.

## Records and evidence

Each loan retains property address, state, county, parcel ID, unit count and owner
of record; lender, origination and maturity dates; optional balance and balance
date; recorded document number; source link/document reference and date checked.
An optional loan reference distinguishes otherwise identical loans, including
undated loans with the same lender and parcel.

Current maturity, evidence status and personal review status are independent.
No maturity date means **Missing**. A date is **Documented** only when source
confidence and property matching are confirmed, source/date checked are present,
and documents do not conflict. Otherwise it is **Unconfirmed**. Confirming a
source is the researcher's attestation; the application does not verify the
underlying document. Loan age never supplies a maturity date.

Append sourced extensions, modifications, refinances, releases and assignments
to history. Verified events require source evidence and date checked. A verified
extension must advance the previous maturity; it updates the current date while
retaining the original date and history. An unverified conflicting date remains
unconfirmed. Explicit document conflicts continue to block documented status.
Verified releases/refinances remove the old loan from the active list without
deleting it. Enter a replacement loan as a separate record.

## Dates and filters

Results sort by current maturity, with missing dates last. Filter state, county,
unit count, evidence/review status and maturity bucket; include inactive history
when needed. All comparisons use dates rather than elapsed-hour timestamps.

The Ohio pilot requires OH, 4–300 units inclusive, documented maturity and an
active loan whose date is between six and eighteen calendar months after the
as-of date, inclusive. Month ends clamp to the destination month's last day.
Other buckets are matured (strictly before as-of), due from as-of until the
six-month boundary, over eighteen months, and missing. The six-month boundary
belongs to the pilot bucket.

## CSV and storage limits

Download the template for exact column names. Dates use `YYYY-MM-DD`; history is
a JSON array in its CSV cell. Export preserves sources, prior dates and history,
and escapes spreadsheet formula prefixes reversibly. Importing the same data
twice skips duplicate loans. Conflicting identities are reported without
silently overwriting existing research. Invalid/conflicting data reports its CSV
row and reason; valid rows can still be imported.

Imports are additive and limited to 1 MB and 1,000 data rows per batch. A workspace
and its export support up to 10,000 loans; split larger exports into import-sized
batches when transferring them. Use review controls and sourced history for
updates. In-place editing of the original property/loan fields is not supported
in this version. History follows entry order; date checked is not a separate
recorded-event effective date. Property facts are retained on each loan.

## API and access

`/v1/loan-watchlist` provides authenticated list/create, `PATCH /{id}` for review
and evidence flags, `POST /{id}/history`, `POST /import`, `GET /export`, and
`GET /template`. Reads and writes are workspace scoped. Admin/editor roles may
write; viewers and public-demo sessions cannot write. PostgreSQL migration
`20261224_0001` adds only the independent research table, with forced tenant RLS.
Organization portability/erasure includes these records.

## Validation

Use synthetic records and a project Python environment with the repository's
requirements and test tooling. Install frontend dependencies with `npm ci`.

```sh
make test-loan-watchlist PYTHON=/path/to/project/python
make test-loan-watchlist-postgres PYTHON=/path/to/project/python
make test-loan-watchlist-browser PYTHON=/path/to/project/python
npm test
npm run build
```

The PostgreSQL helper accepts no existing database URL. It starts a fresh owned
local container from a cached PostGIS image with `--pull=never`, runs migrations,
drift/RLS/reconciliation checks, verifies migration down/up and cleans up. The
browser harness always uses disposable SQLite. Neither establishes production
migration or runtime acceptance. Tests cover calendar boundaries and adjacent
days, missing/uncertain/conflicting evidence, extension/release history, two loans
per parcel, row errors/idempotence, source-bearing export/reload, role/tenant
isolation, and unchanged saved deals/underwriting.

Automatic Vercel Git deployment is disabled specifically for the publication
branch `codex/loan-maturity-watchlist-pr`; this does not change deployment settings
for other branches. Publishing this draft does not authorize a migration,
production rollout, source acquisition, outreach or paid service.
