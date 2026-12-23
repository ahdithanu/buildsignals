# Commercial evidence API

This additive slice reuses BrandProfile, PermitBrandMatch, PermitRecord, RawSourceRecord and PermitEvent. It adds no tables and requires no migration. Existing ingestion retains source versions; existing company APIs manage the catalog. No new source connector, schedule, paid service or producer is activated.

Enable the backend with `COMMERCIAL_EXPANSION_ENABLED=true`; it is disabled by default. The initial catalog selection is Starbucks, Whole Foods Market, Costco, Trader Joe's and Chick-fil-A. Operators can select other existing catalog keys using `COMMERCIAL_EXPANSION_COMPANY_KEYS` without application changes. Missing company profiles are not silently seeded.

Authenticated tenant members can GET `/v1/commercial-events/companies`, `/v1/commercial-events`, and `/v1/commercial-events/{id}`. The list accepts brand_id, development_status, verification_status (unverified/inferred), min_confidence, building_permit event_type, UTC-offset-aware observed_after/observed_before, limit1–200 and offset0–10000. Pagination has a stable match-ID ordering and has_more. Detail exposes at most100 retained permit lifecycle events and a truncation indicator. Write methods are unsupported.

Every projected item binds the current canonical permit to the same latest raw version as its company match, source, external identity and tenant. A stale match is excluded. Rejected/retracted matches and inactive permits/companies are excluded. Source URLs are restricted to HTTP(S) without embedded credentials; invalid coordinates and unknown dates/valuation remain null. Raw payloads are never returned.

An analyst-confirmed company match is labeled inferred evidence, never a confirmed corporate opening. A permit can concern an alteration, sign or existing location. This slice does not infer proposed locations, construction starts, openings, closures or cancellations from permit status. Those canonical cross-source event types remain future work.

Observation-date filters apply to the current retained projection. They do not reconstruct earlier canonical fields or earlier review decisions. historical_known_then is false and predictive_status is unvalidated. Permit lifecycle entries retain both occurred_at and raw observed_at but are not guaranteed exhaustive revision history. The existing immutable temporal framework remains the basis for later research datasets; this UI projection must not be used as historical known-then training data.

No investment opportunity score or predictive claim is produced. Production data qualification, source licensing/currentness, live capture, PostgreSQL acceptance and rollout remain separately gated. Clearly labeled synthetic fixtures test functionality only.
