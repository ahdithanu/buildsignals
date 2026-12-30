# Private property research workflow

This workflow takes a customer-provided property list from import through fit,
evidence review, a shared shortlist and a source-bearing research brief. Research
properties are stored separately from saved deals and underwriting. Importing,
reviewing or saving a research property does not create a deal or change grades,
assumptions, calculations or outputs.

## Start or join a workspace

1. Register an account and sign in. Each new account starts in an empty private
   workspace; public-demo records are not copied into it.
2. To collaborate, each teammate registers first. A workspace administrator can
   add that registered email from **Team**, choosing Editor or Viewer. Membership
   is granted immediately; this is not an emailed invitation flow.
3. A teammate opens **Settings → Workspace access**, selects the shared workspace
   and chooses **Switch workspace**. Confirm its name and the displayed role.
4. Open **Watchlist / Deal Inbox → Import CSV** to start the research list.

The public demo remains separate and does not provide access to these private
property tools. A populated customer workspace is not provisioned automatically.

## Import the research list

On **Property intake**, download the CSV template, choose a UTF-8 CSV, then use
**Preview CSV**. Preview shows normalized values, row numbers and reasons for
invalid, duplicate or conflicting rows. It writes no properties. **Import new
properties** commits only rows marked new; excluded rows remain visible.

The supported columns are:

```text
address,city,state,zip_code,county,parcel_id,unit_count,owner_of_record,source_name,source_record_id,source_reference,checked_date
```

Address, city and state are required. Parcel matching additionally requires
county. A source record ID requires a source name. Dates use `YYYY-MM-DD`;
checked dates cannot be in the future. Missing units remain missing, and zero
remains a known zero. References are stored as text and are never fetched or
independently verified.

Files are limited to 1 MiB and 500 data rows, with a separate 2 MiB multipart
request limit. Matching uses normalized whitespace/case for address, city and
state, plus optional state/county/parcel identity. It does not geocode or perform
fuzzy matching. Contradictory rows sharing an identity are held for review rather
than merged. Existing properties are not overwritten.

The preview fingerprint binds the active workspace, exact file and current
matching state. Import reparses and rechecks the file; changed matches or a
uniqueness race require a new preview. Reimporting an identical file after a new
preview adds no duplicate properties. Changing file or workspace clears preview.

Lists and exports are paginated. The UI exports its current 100-record page and
discloses omissions; the API permits up to 500 records per page. Source-bearing
CSV exports escape formula-like text without changing stored values. Such cells
are spreadsheet-safe exports, not a lossless reimport format.

## Apply a saved research buy box

Open **Review saved buy box** from intake. Save a name and at least one state or
unit-count criterion; county requires state. Unit bounds are inclusive. The Ohio
preset is an editable draft until explicitly saved.

| Result | Meaning |
| --- | --- |
| No saved buy box | No criteria are configured; properties do not automatically match. |
| Fits stated criteria | All applied criteria match recorded intake fields. |
| Excluded | A known field fails a criterion, even if another required fact is missing. |
| Unknown | No known mismatch exists, but a required comparison lacks a usable fact. |

Each criterion explains its expected and recorded values. County is compared
with state, and missing units are not zero. Draft edits do not change applied
results. Saves require the displayed version; concurrent changes return 409 and
preserve the draft until explicit reload. Fit exports retain applied criteria,
version, explanations and source data, and reject a changed criteria version.

Research fit is not an investment score or underwriting verdict. It uses original
imported facts, not competing manual claims. Owner of record is not a claim about
beneficial ownership, availability or seller intent.

## Review evidence

Choose **View evidence** for a property. Supported facts are address, city,
state, ZIP code, county, parcel ID, unit count and owner of record. Imported source
references are CSV row associations, not field-level verification.

Editors and administrators can record competing claims with sources, property
match, date checked and a separate fact-as-of date. The view distinguishes
missing values, missing references, uncertain matches and apparent conflicts.
Different values may reflect dates or property matching; newer evidence does not
automatically win. All evidence remains unreviewed and not independently verified.

Withdrawing a manual claim requires a reason and retains its original value,
source and dates in history. Exact duplicates neither multiply nor reactivate
withdrawn claims. Claims do not overwrite imported facts, criteria or recorded
fit. Up to 200 manual claims, including withdrawn claims, are retained per
property, plus up to eight derived CSV associations. Incomplete display coverage
is explicit and cannot establish an absence of facts or conflicts.

A source last checked more than 90 days ago receives a research recheck reminder.
That is not fact expiry or proof of source freshness. Development and financing
coverage are **not connected**; this does not prove no activity or no loans.

## Keep a shared review queue

The **Property review queue** includes imported properties without creating a
review row on read. They start as **Unreviewed**. Editors and administrators can
save **Saved**, **Dismissed** or **Follow-up**, or reset to Unreviewed. Dismissed
properties remain available through their filter.

Notes are optional, up to 1,000 characters. An optional date-only follow-up date
is allowed only with Follow-up. These choices record the workspace's current
research disposition. They do not create deals, send outreach, assign an owner
or schedule notifications. This is current shared state, not a complete edit
history.

Saves require the displayed review version and reject stale updates with 409.
Saving changes only that card locally, preserving other unsaved drafts. Refresh
updates order and pagination and explicitly discards drafts; filter/page changes
also discard drafts as labeled. After a save, page navigation waits for refresh
or a filter change. Dated follow-ups sort earliest first on a fresh load, followed
by undated properties and stable creation-time/ID ordering. This is workflow
ordering, not a property ranking model.

## Read and export a property brief

Choose **View brief** from intake, fit, evidence or review. The read-only brief
combines recorded fit, sources, apparent conflicts, missing facts, review state
and deterministic next research steps. It includes withdrawn history and the
explicit development/financing gaps. Suggestions create no tasks or contact.

Evidence, saved criteria and review are read together. PostgreSQL uses a bounded
repeatable-read, read-only transaction with tenant and connection-context checks
and rollback; SQLite provides a local snapshot-read contract. The snapshot helper
releases the authentication read connection before acquiring its own connection,
and refuses unsupported connection-bound sessions or pending ORM writes.

Brief and evidence exports require the displayed content fingerprint. Briefs
support Markdown and JSON. Export reads a coherent current view and returns 409
if it no longer matches. The brief UI then blocks export until a successful
explicit refresh; the evidence UI reports the conflict and asks for a refresh. It does not silently download a different brief. Markdown includes a
readable facts/source summary and a complete snapshot appendix, escaping untrusted
text and active links. JSON retains original source data. No source URL is fetched.

The fingerprint binds returned content, including sources, dates, criteria,
review version/note/date, limits, method and tenant/property identity. It is not a
signature, immutable ledger or archived historical snapshot. The snapshot as-of
date is the UTC assessment date, not proof every fact was true that day. A UTC
date rollover can invalidate a fingerprint without a stored-row change.

## Permissions, storage and limits

| Action | Viewer | Editor | Administrator |
| --- | --- | --- | --- |
| Read properties, preview CSV, read fit/evidence/review/brief and export | Yes | Yes | Yes |
| Commit new properties, save criteria, add/withdraw claims and save review disposition | No | Yes | Yes |
| Add registered teammates and manage workspace membership | No | No | Yes |

Private queries filter by workspace; new PostgreSQL tables enforce row-level
security. Claims and reviews have same-tenant property foreign keys. Organization
portability includes these records, and organization erasure deletes children
before their imported properties. User erasure may clear actor references.
Criteria, evidence and review write envelopes are capped at 16 KiB. Private
feature responses and handled authentication, validation and stale-export errors
carry `Cache-Control: no-store`.

Account recovery has error/retry coverage, but actual email delivery and the
production account lifecycle require environment-specific qualification. Some
legacy read routes can accept an already-issued token until expiry after scope
revocation; this feature does not promise universal instantaneous revocation.

This is customer-provided research, not live inventory, verified ownership,
market-wide coverage, a validated predictive signal or financial diligence.
Customer permission, source-use rights, deployed runtime/schema/security checks
and production smoke remain separate release requirements.

## Verification

Prior local acceptance used synthetic records: 3,569 backend passes with 156
explicit skips, 755 frontend passes, 19 restricted PostgreSQL checks and 17
Chromium browser cases at desktop/mobile widths. Those suites overlap; counts
must not be summed, and skips are not passes. These local results do not attest
the published PR head, a release image or production. Hosted checks for the
publication head are reported separately in the PR.

Focused entry points, using the installed development environment:

```sh
ENVIRONMENT=test DATABASE_URL=sqlite:// REDIS_URL= OPENROUTER_API_KEY= python -m pytest -q tests/test_pilot_workspace_onboarding.py tests/test_property_intake.py tests/test_property_buy_box.py tests/test_property_evidence.py tests/test_property_review.py tests/test_property_brief.py tests/test_property_brief_read_guards.py
npm test
npm run typecheck
npm run build
```

Browser specifications are `pilot-workspace`, `property-intake`, `property-buy-box`,
`property-evidence`, `property-review` and `property-brief` under `e2e/tests/`.
Their backend network-denial flags and browser request guards prevent external
source/model traffic in the workflow tests. The browser harness owns fresh
SQLite storage and servers rather than reusing an existing listener. PostgreSQL
acceptance is separately guarded and requires an owned disposable target, UUID
and physical marker with a restricted role; do not point it at customer storage.
