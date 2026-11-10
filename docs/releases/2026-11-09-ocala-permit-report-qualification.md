# Ocala Issued-Permit Reports: Bounded Qualification

November 9, 2026, America/Los_Angeles. User supplied:
https://www.ocalafl.gov/government/city-departments-a-h/growth-management/building/permit-reports

## Observed Access

Direct web retrieval returned403, but the ordinary in-app browser opened the
official reports page successfully. Its public document index showed 329 items,
20 per page, 17 index pages. Do not call the source inaccessible solely from the
web-fetch result; do not invent a bypass or harvest undocumented endpoints.

The browser downloaded the latest linked PDF, report `PR 2026 11 - 7`, from:
https://www.ocalafl.gov/home/showpublisheddocument/33396/639298085979016371

The local downloaded file is outside Git. SHA256:
`bbfa4d5bdf366ffeb79926e6009d75c6d6ede7c93d934366e5aee2401592ee71`.
Size876,920 bytes, 35 pages. Text extraction succeeded without OCR or LLM calls.
Document period November1 through November7, printed November9, 2026.
Declared permit total116 matches116 distinct visible permit IDs across15 prefixes.
This is an identity/count qualification, not yet acceptance of116 normalized rows.

## Data Contract

Report heading: Permits Issued with Fees Values and Addresses. Permit headers
include permit ID/type/subtype, applied and issued dates, status, address, parcel
reference, valuation and fees. Separate contact sections include personal names,
mailing addresses and phone numbers. Those sections must not enter normalized
records, evidence excerpts, test fixtures or committed raw data. The existing
normalization pipeline should receive only an explicit permit-field allowlist.

This is issuance/confirmation evidence, not complete pending-application coverage.
Application dates in a report downloaded today do not establish historical
known-then observations. A permit reference is not a parcel boundary or ownership
verification, and the report does not establish property availability for sale.

## BJ's Check And Remaining Work

The downloaded one-week report contains neither BJ's Wholesale wording nor the
known7351SW60thAve address. That does not establish absence in the other328
reports, another reporting period, or county records. Postal city Ocala does not
by itself establish City of Ocala permitting jurisdiction; verify the site's
actual boundary/authority before using city-report absence as a conclusion.

User's separate CentralSquare portal URL and its visible permit-search path
returned404 in both the live browser and a standard direct public HTTP check.
The search index still exposes a cached permit/project/property search page.
Cached example permit/address placeholders were not treated as real records.

Next acceptance: supported unattended retrieval; source-use/suppression scope
review and multi-report layout acceptance; then
normal ingestion and verified production scheduling. No source activation,
production rows, bulk backfill or production coverage is claimed in this check.

## Offline Parser Receipt

`app/services/ingestion/ocala_reports.py` uses existing `normalize_permit`
for allowlisted header fields and rejects unfamiliar layouts. Against this PDF:
116 unique IDs, zero duplicates, 116 normalized, zero unparsed; declared total
reconciles and `fully_qualified=1` for this document. Contact sections are excluded from records;
CLI prints counts and hashes only. No network or database writes occur.

Verification: `.venv/bin/python -m pytest tests/test_ocala_permit_report.py -q`
returned 37 passed after resolving wrapped statuses, mixed-case subtype labels,
the ROW layout with no site fields, and the tree-report address marker `0`.
Two addresses and one parcel remain unknown, not invented or geocoded.
Native statuses include HOLD, IN REVIEW and PENDING PRE DEMO INSPECTION;
the report title must never be used as blanket approval evidence.

The new `ocala_issued_reports` factory adapter discovers one bounded index page,
downloads at most two recent PDFs (25 MB / 100 pages each), reconciles each before
emitting anything, and retains only sanitized fields plus per-record report URL,
PDF SHA256 and report window. Checkpoints bind to the report-set hash; a revision
requires restarting instead of silently shifting an offset. Re-fetching overlap
detects revisions only within those two reports, not all 329 archive documents.
No full-snapshot retirement or complete application inventory is supported.

Local connector replay against the actual downloaded PDF recovered all 116
records with report evidence attached and no owner/applicant fields. This is an
offline replay, not an unattended network or scheduled production receipt.

## Activation Gates

Two bounded ordinary GETs through `RetryingHttpClient(timeout=20,max_retries=0)`
on November 9 returned HTTP 403 for both the index and PDF. No cookies, alternate
identity, challenge workaround or retry storm was used. Candidate
`ocala_fl_weekly_permit_reports` remains `technical_hold`, canary disabled, and
absent from the active catalog and recurring regional allowlist.

Required before activation:
1. City-supported machine-readable export or authorized unattended index/PDF
   access, then a canary from the actual worker network. Browser access is not it.
2. Source-specific narrow field/privacy/reuse review, plus another report for
   independent layout acceptance. General public access is not a verified license.
3. Build/review a worker image containing the parser and connector; injecting a
   worker script into the current immutable image cannot supply these modules.
4. Promote under reviewed gates and add incremental recurring reconciliation.
   Run through Scheduler, verify exit code, run status, zero rejects, declared
   totals, stored identities and evidence, idempotent rerun, then API/map visibility.

No live, complete-city, complete-pending or mapped-parcel coverage is claimed.

## Local Integration Tests

The local test exercises synthetic index -> mocked PDF reader -> real parser ->
normal ingestion service -> disposable SQLite. It verifies repeat idempotency,
revised valuation updating the same permit ID, safe raw payload with PDF evidence,
and no mutations to another tenant. This does not prove PostgreSQL RLS or remote
source access. The opt-in local PDF test separately uses the actual PDF reader.

Focused verification with `OCALA_REPORT_PDF` set to the downloaded file:
`python -m pytest tests/test_ocala_permit_report.py tests/test_ocala_connector.py tests/test_ocala_ingestion_flow.py tests/test_ingestion_catalog.py tests/test_ingestion_connectors.py -q`
returned **283 passed**. Scoped Ruff and `git diff --check` passed.

Full backend run initially returned 2211 passed, 70 skipped, 10 failed. Failures
were the expected candidate-key API assertion and stale rollout fingerprints/
pinned manifest digests after adding the held candidate. Local manifest regenerated
with the existing CLI; three render.yaml digest pins and API assertion synchronized.
All affected health/onboarding/rollout tests then passed (65 passed). The full
suite was not rerun after that fix. No production configuration was changed.

The official Building page publishes both the legacy
`https://crwtrakit.ocalafl.org/etrakit3/` link and an external-link wrapper targeting
`http://ocal.csqrcloud.com/community-etrakit/`. Published links alone do not
establish working portal access.
