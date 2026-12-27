# Paid pilot roadmap and feature gaps

## Product decision

Focus the first paid pilot on a small Ohio multifamily owner/operator's
acquisitions lead reviewing 20–100-unit properties in Columbus/Franklin County.
This is a proposed initial buyer and scope, not evidence of customer demand.

Deliver one workflow: **25 customer-provided properties → evidence review →
prioritized shortlist → diligence brief → buyer-selected next action**.
The outcome to test is faster, better-supported property research. Do not promise
proprietary live inventory, seller intent, investment returns, or a validated
Development Velocity signal.

This roadmap takes priority for the first paying pilot over the broader
institutional and enterprise feature backlogs. Those remain longer-term options.
Sequence is dependency-based, not a delivery-date commitment. All gates below
remain open until supported by current acceptance evidence.

## Current acceptance checkpoint

The six core workflow slices—workspace/onboarding, CSV intake, saved buy box,
unified evidence, review queue and property brief—are implemented and hosted-CI
qualified in open PR #303 at a95495b. They are not merged or deployed. The
customer/production checkboxes below remain open: synthetic/local/hosted tests
do not qualify a named customer's workspace, property accuracy or commercial
outcomes. See [current pilot audit](pilot-workflow-publication-audit.md).

The governing order is release acceptance → intended customer onboarding →
25-property evidence audit → commercial proof. Work on disconnected loan/permit
integrations follows the first buyer's demonstrated bottleneck. The five-brand
radar and institutional/predictive roadmap remain deferred; no more interface
features are prerequisites for this pilot.

One approved bounded ECS metadata diagnostic identified a configured immutable
reference, and one separately approved ECR request retrieved a manifest whose
exact bytes matched that digest. Both grants are consumed. This verifies that
one manifest identity only: config/layer bytes, platform, live API/worker identity,
local candidate deployment, schema, rollback, recovery and native/vendor provenance
remain separate gates. The returned config descriptor differs from the retained
local candidate's config ID; that is not a running-image drift claim. This
roadmap grants no further production call, merge or deployment authority. Fresh
target-specific operational approvals remain separate from preparation.

In parallel, the commercial dependency is one Ohio multifamily acquisitions
buyer, their criteria and a permitted 25-property list. Measure baseline versus
assisted research on five comparable properties, factual errors/missing evidence,
accepted shortlist items and buyer-selected next actions. Four weekly reviews,
a renewal decision and the proposed $1,500/30-day price remain hypotheses, not
claimed outcomes. No buyer outreach or customer/source capture is performed by
this document update.

## Feature gaps

“Existing” describes inspected implementation or earlier local acceptance;
it does not establish that the capability works in the deployed customer path.
“Integration gap” means reuse and qualify existing pieces before adding a new
subsystem. Confirm branch/main compatibility when implementation begins.

| Priority | Capability and current foundation | Gap to close | Acceptance for this pilot |
| --- | --- | --- | --- |
| P0 | Private workspace and authentication exist; public demo is read-only and new accounts start empty | Provision a populated, writable reviewer/customer workspace and qualify signup/invite, login, recovery and permissions together | Intended user enters the correct workspace, saves/reloads a candidate and exports it; a second tenant cannot read or change it. Recovery delivery is verified separately in the approved environment. |
| P0 | Separate CSV research-property intake implemented and accepted locally: template, preview, new-only import, deduplication, row errors and source export | Qualify the intended customer's 25-row list and the separately approved production path; identity and source verification remain open | Keep off-market leads separate from underwriting. Preview writes nothing; repeated import creates no duplicates; conflicts stay explicit and existing records remain unchanged. Local synthetic acceptance is recorded below. |
| P0 | Separate saved property buy box implemented locally: state, county and inclusive unit bounds, version-safe saves and per-property explanations | Qualify the customer's criteria and approved production path; asset type and other unavailable facts remain outside this first criterion set | Distinguish matches, known exclusions, missing required facts and no configuration. Keep unreviewed evidence explicit; do not create an investment score or change underwriting. |
| P0 | Unified property evidence implemented locally for imported identity/ownership/unit facts and manual claims: sources, apparent conflicts, missing facts, withdrawal history and fingerprint-bound export | Real-property qualification and scoped permit/loan integrations remain open; those coverage sections explicitly show not connected | Keep check dates separate from fact-as-of dates, preserve competing values, and expose missing sources/matches. Recorded evidence never silently promotes into imported facts, buy-box fit or underwriting. Owner of record does not establish beneficial ownership. |
| P0 | Loan maturity watchlist implemented in standalone PR #302; not released | Integrate the qualified watchlist into the pilot path after its separate release gates | Multiple loans per property, optional deal links, manual/CSV entry, source-bearing export and reload work end to end. Missing dates stay missing; unsupported dates cannot be documented; extensions preserve history and verified releases leave the active list. Underwriting outputs remain unchanged. |
| P0 | Dedicated imported-property review queue implemented and accepted locally: unreviewed, saved, dismissed and follow-up dispositions, notes and optional follow-up date | Qualify the buyer’s weekly review and approved production path; owner assignment and automated reminders remain outside this slice | Disposition, rationale and next research date survive reload, editor/viewer and tenant boundaries hold, and concurrent saves cannot silently overwrite. Saving creates no deal and following up records no contact. |
| P0 | Property brief implemented and accepted locally from the pilot’s existing fit, evidence and review records; separate investigation brief remains in unreleased PR #298 | Qualify customer use and the approved production path; loan/project integrations remain not connected | One read-only brief includes recorded fit, sources, apparent conflicts, missing facts, review disposition and manual research next steps. Markdown/JSON exports match the displayed fingerprint or fail closed; no automatic fact promotion or underwriting change. |
| P0 | Operational tests and local image qualification exist | A production-qualified version of this exact combined customer journey | Registration/invite → import → review → save → brief/export passes on desktop/mobile with the intended role and persistence, plus cross-tenant denial and unchanged underwriting regressions. Local and hosted results are reported separately from production evidence. |
| P1 | Audit/workflow history provides a foundation | Pilot outcome measurement and buyer feedback | Record baseline research time on five properties, comparable assisted time, buyer acceptance/rejection and next actions. Report sample size, evidence errors and missing-data rate; ask for a paid renewal. No inferred investment-performance claims. |
| P1 | Source health and historical corpus work exist | A defensible market coverage/freshness statement | For every marketed source, show permitted use, geography, last successful observation, history and known gaps. Customer-provided evidence can support the first pilot; it cannot establish county-wide coverage. No new capture is authorized here. |
| P2 | Some watchlist/navigation and workflow primitives exist | Material change monitoring for accepted properties | After repeat demand, persist subscriptions and deliver evidence-linked changes with deduplication, corrections, staleness and notification preferences. A source's updated timestamp alone is not project progress. |

## Ordered delivery roadmap

### Phase 1 — Make one customer's list usable

**Workspace slice implemented and accepted locally:** isolated branch
`codex/pilot-workspace-onboarding` in `.worktrees/reviewer-readiness` adds the
missing workspace selector, register-first team guidance and session protections.
Desktop/mobile shared-workspace save/reload/export and restricted PostgreSQL
isolation checks passed with synthetic saved opportunities. See that checkout's
`docs/pilot-workspace-onboarding.md` for current acceptance results. Production
workspace acceptance remains open; no customer account or inventory has been
provisioned. Nearby-parcel shortlist acceptance, property-list import and real
recovery email delivery are separate gates, not established by those tests.

- [ ] **1. Workspace acceptance:** qualify the intended writable workspace,
  account lifecycle and tenant boundaries. Verify with an isolated second tenant
  and real API/browser tests; provisioning or production checks need separate
  authorization. Dependencies: none.

  Local milestone accepted: registration, registered-editor membership,
  membership-backed workspace switching, manual property save/reload/export,
  viewer write denial and outsider denial passed on desktop/mobile and restricted
  PostgreSQL. The parent task stays open for the intended customer and approved
  production path; these tests do not provision that customer.

- [ ] **2. List intake:** connect or extend existing import/storage to accept the
  25-property cohort, preserve source identifiers and report conflicts. Verify
  import/reimport, invalid rows, unresolved identity and reload using synthetic
  fixtures. Dependencies: 1.

  **Local implementation:** branch `codex/pilot-property-intake` in
  `.worktrees/reviewer-readiness` replaces the inert CSV entry point with a
  dedicated research-property list, separate storage/API, server preview,
  tenant-scoped duplicate/conflict detection and guarded import. No deals or
  underwriting assumptions are created. See that checkout's
  `docs/property-intake.md` for current test results and limits. Production and
  customer-data acceptance remain open.

- [ ] **3. Buy box:** persist the customer's criteria and apply transparent
  fit/unknown explanations to the same cohort. Verify boundary values, missing
  facts and workspace isolation. Dependencies: 2.

  Local implementation and acceptance: `codex/pilot-property-buy-box` in
  `.worktrees/reviewer-readiness` adds one named research buy box per workspace,
  state/county/unit comparisons, saved-versus-draft separation, optimistic
  version protection and source-bearing exports with applied criteria. Read
  that checkout's `docs/property-buy-box.md` for current acceptance and limits.
  The customer-specific and production portions remain open.

Checkpoint: a customer can return to the same list and understand why each
property merits review. Do not add acquisition automation to compensate for an
unusable list.

### Phase 2 — Deliver the research decision

- [ ] **4. Evidence review:** connect identity review, evidence status and loan
  history to the property view. Verify conflicting dates, uncertain matches,
  missing sources, extensions, releases and two loans on one parcel.
  Dependencies: 2; PR #302 release qualification for its deployed feature.

  Local evidence-view milestone: `codex/pilot-property-evidence` in
  `.worktrees/reviewer-readiness` combines imported facts and manual claims,
  source/date/match warnings, apparent differences, missing facts and retained
  withdrawal history. It shows the original recorded fit and exports a bounded,
  fingerprint-checked JSON snapshot. Read that checkout's
  `docs/property-evidence.md` for acceptance. Development/financing remain
  explicitly not connected; multiple loans/projects are not pooled into false
  property-level conflicts. Real customer and production gates remain open.
- [ ] **5. Weekly shortlist:** reuse review/assignment/follow-up primitives to
  record buyer disposition, rationale and next action. Verify save/reload,
  permissions and that assignment does not imply contact. Dependencies: 3–4.

  Local slice accepted: `codex/pilot-property-review` in
  `.worktrees/reviewer-readiness` adds a shared manual queue for the imported
  list. Read that checkout’s `docs/property-review.md` for the contract and
  acceptance status. The production/customer, assignment and delivery gates
  remain open.
- [ ] **6. Property brief:** assemble a source-bearing brief and reproducible
  export from reviewed evidence. Verify UI/export consistency, unknowns and
  snapshot binding. Dependencies: 4–5; PR #298 qualification if reusing that
  release. A manually prepared brief can validate demand first.

  Local property-brief slice accepted: `codex/pilot-property-brief` in
  `.worktrees/reviewer-readiness` assembles the current pilot records in one
  read-only snapshot, with source-bearing Markdown/JSON exports. See that
  checkout’s `docs/property-brief.md` for the contract and acceptance status.
  No PR #298/#302 release or live permit/loan integration is assumed.

Checkpoint: complete the full path on desktop/mobile against the actual API;
retain evidence, prevent cross-tenant access and demonstrate unchanged saved
deals and underwriting calculations. No synthetic fixture proves market coverage.

### Phase 3 — Earn the renewal

- [ ] **7. Measure usefulness:** compare research time on five equivalent
  property reviews; review factual errors and missing evidence with the buyer.
  Record accepted next actions without treating them as completed transactions.
  Dependencies: 5–6.
- [ ] **8. Deliver four weekly reviews:** use an assisted service where needed,
  disclose data limits, and collect a renewal decision and reasons.
  Dependencies: 7 and the release/operational gates below.
- [ ] **9. Select the next automation:** build change alerts, bulk review or a
  requested export/integration only when repeated pilot usage establishes the
  bottleneck. Dependencies: observed customer demand; not a prerequisite to sell
  the bounded assisted pilot.

Commercial hypothesis: $1,500 for a 30-day assisted pilot covering up to 25
customer-provided properties and four weekly reviews. Validate willingness to pay;
this is not a market benchmark or a revenue forecast. Agree deliverables and
limitations before charging; manual invoicing can precede billing automation.

## Release and operational gates, separate from feature work

- Unmerged PRs #298, #301 and #302 are not deployed capabilities. Reconcile
  overlap with main and release only the minimum needed slice; the five-brand
  radar is not a prerequisite for this multifamily pilot.
- Local clean advisory scans do not attest the running production image.
  Registry/runtime identity, schema, configuration, roles, network, rollback,
  recovery delivery and restore/isolation evidence still require fresh review.
- The recent bounded ECS shape diagnostic identified an over-limit command
  field in the original metadata projection. That diagnostic grant is consumed;
  fixing/qualifying a versioned projection and obtaining any new observation
  authority are separate work. No production readiness claim follows from it.
- Customer-data storage/use permission and source redistribution rights must be
  explicit. No scraping or new source capture is part of this roadmap update.
- This document authorizes no merge, deployment, production call, intake,
  repair, source activation or paid service. Preserve existing release approval
  packets and do not reuse old images or consumed execution grants.

## Defer until the pilot proves demand

Nationwide source expansion; additional brand radars; generic AI chat; automated
owner outreach; contact enrichment; automated billing; major dashboards; new
underwriting models; SSO/SCIM absent a buyer requirement; lender/securities
exposure graphs; and institutional portfolio integrations.

Keep Development Velocity and other proprietary predictive signals in research
until the corpus, time semantics, holdout evaluation and independent go/no-go
gates are accepted. These are longer-term research gaps, not requirements for
selling an honestly scoped, source-backed research workflow.

## Existing roadmap relationship

- [Acquisition pilot checklist](acquisition-pilot-checklist.md): implementation
  history and reusable workflow foundations; historical passes are not fresh
  deployment attestations.
- [Institutional intelligence roadmap](institutional-intelligence-roadmap.md):
  temporal corpus, proprietary-signal validation and later institutional product.
- [Enterprise product roadmap](enterprise-product-roadmap.md): enterprise
  integrations and administration, prioritized by actual customer requirements.
