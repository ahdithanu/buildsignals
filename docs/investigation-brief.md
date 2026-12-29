# Evidence-linked investigation brief v1

## Product decision

BuildSignals now has a local, deterministic investigation brief on permit detail pages. An authenticated analyst selects **Build investigation brief**, reviews the recorded facts and source-version differences, and downloads a Markdown snapshot with evidence identifiers, timestamps, scope limits and verification steps. This implements the sourcing and evidence discipline from the supplied CRE playbook without turning seminar anecdotes into investment scores.

The brief complements existing company review, graph, parcel review, assessments and saved-work features. It does not add a CRM, mortgage connector, ownership assertion, property valuation, seller-distress score or validated Development Velocity output. A narrowly defined acquisition-team pilot can inform this workflow; it does not replace the institutional roadmap or establish qualified coverage of a new market.

## API and architecture decision

`GET /ingestion/permits/{permit_id}/investigation-brief` is an additive authenticated, tenant-scoped read with `Cache-Control: no-store`. Admin, editor and viewer roles may read. Valid authenticated demo identities may use this specifically allowlisted GET; other methods remain denied. No migration, new persistence table, model call, source request or data mutation is required.

The response identifies the filing, stored canonical facts, exact compared raw versions, current company-match review state, supported graph relationships, unassessed research hypotheses, counterevidence, unknowns, verification steps and source citations. Current source-field changes are not labelled as construction milestones. In particular, `updated`-only raw drift explicitly does not establish project progress. A first observation establishes no prior state; ambiguous timestamps or unavailable payloads abstain.

Company-match confidence is labelled separately from investment confidence. Rejected company reviews and historical graph relationships are sourced counterevidence. No counterevidence supplied is not a statement that none exists. An application or approval does not establish an opening. Owner motivation, financing, ownership, sale availability, zoning/entitlements, market coverage and investment merit remain unestablished unless independently verified through existing applicable workflows.

### Snapshot and evidence binding

PostgreSQL uses a dedicated REPEATABLE READ, READ ONLY session with explicit tenant context and disabled autoflush. The route first releases its completed authentication read checkout, preventing pool-size-one contention; pending writes are refused. The read snapshot applies 10-second statement and 1-second lock timeouts and always rolls back/closes. SQLite development uses the existing session without autoflush and does not claim PostgreSQL isolation.

An evidence fingerprint hashes the returned content and method version, excluding only generation time and the fingerprint itself. Raw source hashes are computed from the bounded, canonicalized payloads actually consumed; graph citation records have no invented raw-content hash. Review-state hashes cover the bounded rejection record. This is a coherent request-time research snapshot, not a historical known-then replay, publisher-currentness certificate or causal-validation result.

Stored canonical facts are labelled as stored and are not claimed independently reconciled to every raw field. Filing source links provide current filing context; historical URLs are not independently retained. Collection time, source-updated time and generation time remain distinct. Download is entirely client-side and stores nothing on the server; it is not an approval or publication action.

### Resource and privacy bounds

- Raw payloads: SQL byte-size cap 64 KiB before transfer, text projection before controlled JSON decoding, maximum JSON nesting 32. Invalid/non-object/nonfinite/deep payloads abstain. Current raw identity, source, tenant, record type, external identity and accepted run are checked.
- History: at most two candidate predecessor rows; tied ordering abstains. Displayable changed field names use a reviewed allowlist. Unknown raw field names and values are not emitted.
- Companies: at most 20 shown with a 21st-row truncation control. Graph traversal is bounded to roots and one hop, at most 20 relationships and five cited evidence records each, with explicit truncation flags. No person entities are displayed.
- Queries project only used scalar fields. Graph payloads/excerpts, source settings, unused attributes and owner/contact fields are not fetched for this brief. Filing description is truncated in SQL.
- Source links permit HTTP(S) without embedded credentials. React renders source text as text; Markdown export escapes untrusted text and rejects unsafe source links.
- Tenant/permit changes reset requested state. Expired authentication, refetch errors, in-flight refreshes and mismatched permit responses hide the brief/export instead of serving stale evidence as current.

## Verification

The acceptance cases use explicitly synthetic fixtures in disposable local databases. They do not prove qualified acquisition coverage of a new market, actual production reprocessing, actual publisher freshness or a customer pilot result.

Commands:

```sh
python -m pytest -q tests/test_investigation_brief.py tests/test_investigation_brief_workflow.py
npm test
npm run typecheck
npm run build
npx playwright test -c e2e/investigation.config.ts
```

The dedicated browser harness owns fresh SQLite data and loopback 8189/8190 servers, exercises desktop/mobile, reads the real API, exports Markdown, verifies failure/retry behavior and rejects foreign-tenant navigation. It blocks external browser requests and never accepts an external database target. Independent restricted PostgreSQL checks additionally verify RLS under a non-superuser role, repeatable-read/read-only/no assigned transaction ID, exact identity denial, UTF-8 byte limits, pool-size-one access and coherence during a concurrent update.

Accessibility uses semantic sections/headings, real buttons, keyboard-operable evidence details and status/alert regions; responsive browser checks reject horizontal overflow. No statistical performance or financial-return claim is made. No schema migration is introduced; rollback is reverting this feature's application changes, not changing stored source data.

See [pilot acceptance](investigation-brief-pilot.md) and [financing-source qualification](financing-evidence-qualification.md).
