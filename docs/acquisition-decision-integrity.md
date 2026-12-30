# Acquisition decision integrity

This additive slice extends the private research-property workflow; it does not
change underwriting formulas or create a general CRM/event platform. Product
changes build on PR303; research methodology changes remain independently reviewable.

## Trust semantics

The existing numeric deal rubric and deprecated `risk_level` bands retain their
values for compatibility. They are labeled legacy recorded-input screening bands,
not economic attractiveness, investment risk or predicted returns. A read-only
`GET /v1/deals/{id}/score-explanation` exposes the method, factors, recorded inputs,
missing fields and observed zero values without scoring or provider calls.
Customer memo generation is deterministic even when a model is configured; it
issues diligence questions, not generated buy/sell verdicts. Existing analyst-edited
or historical memo text is not rewritten and is labeled accordingly.

Metro research retains its descriptive 70/30 ranking for compatibility. Residential
authorizations, competitive-supply uncertainty and investment quality are separate
fields/presentations. Authorizations are not multifamily-only deliveries, completed
supply, absorption or investment attractiveness. Unknowns remain distinct from zero.

## Private decision schema

`property_decision_events` stores tenant/property/actor IDs, server capture time,
review version/disposition, optional explicit pursue/reject/monitor intent,
rationale/thesis/reason codes, correction reference, idempotency key/request hash,
capture-basis label, schema/method versions, evidence fingerprint and exact frozen
JSON/Markdown with separate hashes. Same-tenant/property composite constraints
protect subject and correction references. Actor and capture time come from the
server, not request-supplied identity. No customer aggregation or shared learning.

The old current-review projection and `{review: ...}` response remain available.
Every accepted review save captures history; old callers are explicitly labeled
`server_current_at_save`, never proof of displayed evidence or explicit intent.
The new UI confirms a fingerprint from `/property-review/{id}/decision-basis`.
The basis fingerprint normalizes only technical read-contract/hash labels; property,
criteria, evidence, conflicts, completeness and prior review remain bound.
A client-confirmed snapshot proves input consistency, not that a human read or
understood every source. Prior review versions are not retrospectively invented.

## Transaction and failure handling

All research mutations use organization-before-property lock ordering. Decision
writes use a shared organization lock and exclusive property lock; criteria writes
use an exclusive organization lock, including absent-row criteria creation. Evidence
writes share the property-lock discipline. Capture the basis, compare its expected
fingerprint, update the optimistic review version, append event/bytes and commit
once. No post-commit snapshot fetch. Any failure rolls back both projection and event.

Idempotent same-actor/same-request replay returns the saved response without another
event, including after current evidence changes. Reusing a key for different input
or a stale version/basis returns 409. Generated legacy keys use a reserved namespace.
Oversized frozen snapshots are rejected without saving a review. History is bounded
and paginated; exports return stored bytes after integrity checks, not fresh prose.

Ordinary ORM/SQL update/delete and PostgreSQL TRUNCATE are blocked. History is
immutable while its workspace exists. Explicitly authorized, confirmed whole-tenant
erasure is an intentional privacy exception: database deletion is permitted only
after the owning organization is gone. Tenant exports include history. There is no
runtime GUC, global bypass switch or ordinary event-delete endpoint.

## Migration and rollback

Migration `20261229_0001`, after `20261225_0004`, is additive. Upgrade only through a
separately approved deployment plan. Review existing backup/recovery, role/TLS and
exact image prerequisites before production use. No production migration ran here.

Application/UI rollback should preserve the new table, triggers and captured data.
The old review payload remains accepted by the new backend and is recorded as
server-current capture. A previous frontend can therefore use the compatibility
API; do not assume the previous backend image is qualified for erasure/history
behavior. A backend rollback needs a qualified compatibility build retaining history
and erasure safeguards, or approved maintenance that pauses affected writes.
Production rollback/recovery acceptance remains open.

`alembic downgrade 20261225_0004` is only for an independently verified empty test
or new empty installation. Nonempty history refuses downgrade. PostgreSQL takes
an exclusive table lock, temporarily relaxes FORCE for the table-owning migration
role's global empty check, restores FORCE and refuses any nonempty table. Runtime
RLS stays forced; no tenant-visible-empty shortcut permits dropping other tenants'
history. SQLite performs the corresponding global nonempty refusal. Never delete
customer decisions to make downgrade pass.

## Qualification boundary

See [current acceptance](defensibility-acceptance.md). Local unit, restricted local
PostgreSQL and Chromium results do not establish hosted acceptance for a new head,
production operation, source authenticity, predictive validity or customer value.
