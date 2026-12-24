# Commercial expansion: audit and approved implementation plan

Audit baseline: main `565cca2739b46900fde818df53230235b1b5e0d9`. This document records source inspection, not production acceptance. No new source capture, paid service, production data modification, merge or deployment is authorized.

## Reuse and constraints

| Surface | Existing infrastructure | Slice decision |
|---|---|---|
| Company identity | BrandProfile, aliases, company catalog, brand matching | Reuse tenant catalog; no second company master. |
| Acquisition | Connector factory, ArcGIS/CKAN/CSV/JSON/planning adapters, raw records and observations, normalization, scheduler/health/access policy | Reuse adapters and retained provenance; new live-source activation stays blocked. |
| Evidence lifecycle | PermitEvent, PlanningRecord, raw observations, external references | Project current permit matches and retained PermitEvent evidence; TemporalObservation/TemporalEvent remain reusable future historical infrastructure. Do not relabel filings as confirmed openings. |
| Geography | GeographicMap, located permits/parcels, radius searches, national/state aggregates | Reuse map; unknown coordinates remain unmapped. Geographic accuracy is not established by fixture rendering. |
| Product | Brand expansion, permit review, planning, evidence graph, nearby candidates and saved opportunities | Extend existing shell and authenticated API; no disconnected app. |
| Research | eval/replay snapshot manifests, corpus binding, DV evaluation protocol, activity baseline | Extend qualification contract; historical capture today cannot become known-then evidence. |
| Agents | Bounded research subprocess/runtime and structured evidence | Defer additional agents until deterministic slice has measured extraction/evidence quality. |
| Operations | Alembic, tenant scoping/RLS, CI browser/Postgres checks, source schedules and access guards | Existing schema read projection only; never run deployment workflows or migrations against production. |

The repository contains implemented functionality, synthetic browser fixtures, retained historical snapshots and documented future work. Their presence is not proof of active live ingestion or predictive validity.

## PR reconciliation

| PR | Overlap | Treatment |
|---|---|---|
| #291 | Reviewed retail signal → parcel → saved opportunity | Reuse established contracts; do not duplicate or merge the unmerged implementation implicitly. |
| #296 | Company catalog/matcher correctness | Keep as a separately reviewed dependency; do not assert its production repair has occurred. |
| #298 | Investigation briefs and dependency remediation | Preserve source/image/release gates. |
| #287 | Geographic ranking and appreciation backtest | Compare methods before implementing future ranking; no duplicate nationwide score. |
| #270 | Parcel availability freshness | Preserve freshness semantics; nearby candidates are not for-sale listings. |
| #260 | Gated historical intake | Historical provenance and capture approvals remain separate. |
| #299 (merged) | Research metro coverage | Baseline already includes it; reuse rather than rebuild. |

## Approved increments and affected files

1. Event foundation: backend-owned commercial schemas/services/routes and route registration, projecting current permit/company matches and retained PermitEvent records; historical temporal reconstruction is deferred. Existing brand identity and source identity remain authoritative. This slice adds no table and requires no migration. General cross-source event writes are deferred; revisions expose retained evidence rather than inventing opening histories.
2. Five-brand radar: frontend-owned API/types and existing application routes/navigation/map components. Initial brands: Starbucks, Whole Foods, Costco, Trader Joe's, Chick-fil-A. Catalog changes use existing configurable catalog facilities.
3. Local source-to-map proof: clearly synthetic opt-in E2E fixture, actual disposable API, role isolation and source/evidence detail. No fixture is represented as a captured live source.
4. Research qualification: snapshot-bound cutoff contract, 12/36/60-month horizons and explicit insufficient-coverage outcome. No predictive score or causal result without a qualified dataset.
5. Acceptance: backend/API/schema/idempotency/revisions/tenant tests, frontend contract/filter/unknown-data tests, build/type/lint, real desktop/mobile browser journey and migration upgrade/downgrade checks where local infrastructure permits. PostgreSQL skips and local infrastructure failures remain explicit.

No migration is required for this read projection. Exact HTTP contracts are recorded with the implementation. No new paid dependency is required. Initial score weights, if later introduced, must be versioned heuristic configuration with coverage/freshness/missing-input disclosure. Investment opportunity scoring is withheld without valuation and operating fundamentals.

## Source and research qualification backlog

The next source decision must establish permitted access, license/retention/redistribution rights, identity stability, event semantics, coordinates, source publication versus first observation, pagination, incremental revisions, cost/rate limits and failure behavior. Existing public adapters are reusable software, not authorization to call a source. Source cost is currently unknown; approved execution spend for this slice is zero. Estimate engineering effort only after that qualification: roughly 2–5 working days per straightforward existing-adapter source, longer for document extraction or licensing review; these are planning ranges, not quotes.

A credible experiment needs events observable at the prediction cutoff and sufficiently mature outcomes plus matched controls and demographic/trend baselines. Outcomes captured later may serve as outcomes, never retroactive input features. Freeze geography assignments and split by time and geographic groups; hold out control/negative-control periods and brands; report attrition, revisions, uncertainty and ablations. Rental, employment and population outcomes must have documented vintages. Missing historical coverage blocks statistical claims. No model performance, causal relationship or investment recommendation is established by this slice.

## Release assessment

Local tests do not qualify a production image or deployment. Live-source acceptance, historical coverage, source rights, advisory closure, exact registry/runtime attestation and production schema/configuration readiness remain separate gates. No merge or deployment follows automatically from completion.

## Executable research and source contract

`eval/commercial_expansion.py::qualify` is an offline eligibility gate, not an estimator. It requires timezone-aware prediction/observation dates and a frozen snapshot identifier, excludes observations after the prediction cutoff, checks calendar-month outcome maturity at12/36/60months and requires qualified controls. Eligibility permits research review only; predictive validity remains unvalidated. It cannot independently attest the supplied snapshot or control quality. Use the existing `eval/replay/manifest.py` and `corpus_binding.py` integrity/qualification facilities when constructing actual datasets; digests establish integrity, not independent auditor authenticity. Run `DATABASE_URL=sqlite:// REDIS_URL= OPENROUTER_API_KEY= python -m pytest -q tests/test_commercial_research.py`. Six tests passed locally, including future-observation exclusion, immature outcomes, unsupported horizons and naive-date refusal. No regression coefficients or investment scores are produced.

Source adapter implementation remains the existing ingestion connector interfaces. Commercial routes consume stored records; they do not discover or fetch sources. Local browser fixtures must identify themselves as synthetic, and provenance URLs in fixtures are not measured live coverage. The source-acquisition acceptance criterion is OPEN under the user's no-capture instruction.

Scoring methodology for this increment: no Commercial Expansion, Economic Momentum, Housing Demand, Supply Risk, Market Distress or Investment Opportunity score is emitted. A company-match confidence is an extraction/review attribute, not probability of an opening or return. Historical filing activity is not a confirmed future development. Future score work needs versioned definitions, normalization denominators, missing-input thresholds, empirical validation and explicit heuristic labeling.

### Local qualification runner

Run `python -m eval.commercial_expansion request.json` with a local JSON object containing `prediction_at`, `outcome_as_of` (ISO8601 with timezone), `event_observations` (ISO8601 list), `horizon_months` (12,36or60), `snapshot_id` and `controls_available`. This is a reproducible coverage decision only; it does not load or authenticate that snapshot. No source requests or models are invoked. The current production corpus has not been qualified for this commercial research use case.

## API and feature activation

The additive read API is `/v1/commercial-events`: `/companies` lists the tenant's active configured catalog brands, the collection returns bounded current permit/company matches, and `/{event_id}` includes at most100retained permit lifecycle revisions with truncation disclosure. Filters include company, development status, inferred/unverified match status, confidence and observation window. The API defaults off behind `COMMERCIAL_EXPANSION_ENABLED=true`; company keys are operator-configurable through `COMMERCIAL_EXPANSION_COMPANY_KEYS`. The initial configured keys are starbucks, whole_foods, costco, trader_joes and chick_fil_a. Existing company-management APIs provide extensibility; no catalog mutation happens merely by opening the radar.

Every result must have tenant-consistent match/brand/permit/raw records, matching latest raw identity, source and external identity. Rejected/retracted matches and inactive permits/brands are excluded. Coordinates outside valid finite ranges are unknown; source URLs are limited to credential-free HTTP(S). Current canonical fields and retained permit revisions are explicitly not a historical known-then or exhaustive corporate-event ledger. Confirmed company review maps to inferred commercial evidence, never confirmed opening. No confirmed openings, relocations, closures, investment values or opening dates are fabricated from permit matches.
