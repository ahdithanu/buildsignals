# Requested Market Qualification Queue

Owner intake, November 10, 2026. These are priority investigation markets,
not verified projects, live inventory, activated sources or statewide coverage.
Company examples are not a detection allowlist. This queue does not alter the
production catalog, rollout manifest, source rights, schedules or tenant data.

## Requested Markets

The original two lists contained ten entries and nine distinct labels. Cherry
Hill appeared in both lists and is represented once. The owner then explicitly
confirmed two replacements: Los Angeles, CA replaces La Prada; Maricopa County,
AZ replaces Apache Junction/TCO. The queue therefore contains nine markets, not
eleven. Preserve the former labels as intake history, not separate active targets.

| ID | Requested market | Intake status | Next qualification action |
|---|---|---|---|
| swedesboro_nj | Swedesboro, NJ | qualification_requested | Verify the permitting authority and parcel boundaries; a nearby postal address is not sufficient. |
| deptford_nj | Deptford, NJ | qualification_requested | Resolve the municipal authority; do not substitute West Deptford or countywide inventory. |
| cherry_hill_nj | Cherry Hill, NJ | qualification_requested | One deduplicated market request; qualify planning, commercial filings and parcel evidence. |
| freehold_unresolved | Freehold | identity_pending | Confirm state and governing municipality; if New Jersey, distinguish Borough from Township. |
| vero_beach_fl | Vero Beach, FL | qualification_requested | State-normalized intake; verify city versus county authority and parcel jurisdiction before sourcing. |
| east_lansing_mi | East Lansing, MI | qualification_requested | State-normalized intake; qualify the actual municipal sources, not a metro research proxy. |
| san_francisco_ca | San Francisco, CA | configured_live_unverified | Reuse existing permit/planning entries; verify actual tenant inventory, freshness and scheduled runs. Parcel gates remain separate. |
| los_angeles_ca | Los Angeles, CA | configured_live_unverified | Owner-confirmed replacement for La Prada. Reuse the submitted-building-permit entry; recheck publisher freshness and distinguish City from County. |
| maricopa_county_az | Maricopa County, AZ | existing_candidate_hold | Owner-confirmed replacement for Apache Junction/TCO. Preserve existing planning and parcel use-rights gates; county scope does not establish municipal coverage. |

Vero Beach and East Lansing are normalized market labels, not a claim of verified
source scope. Unresolved labels stay visible and do not become invented projects.

## Existing Repository Evidence

Offline inspection of `codex/reviewed-city-expansion` at e9ef590 found:

- `san_francisco_ca_building_permits_primary_address` and
  `san_francisco_ca_planning_department_non_project_records` already in
  `app/services/ingestion/catalog.json` and `production_rollout.json`. Do not
  create duplicate connectors. SF parcel ownership/sale-evidence limits are in
  `docs/parcel_source_onboarding_decisions.md`.
- `los_angeles_ca_building_permits_submitted` is already cataloged and listed in
  the rollout manifest. This does not establish a current successful schedule,
  citywide completeness or an admitted Los Angeles County parcel feed. Its
  recorded publisher-freshness enforcement hold needs requalification; do not
  equate disabling a freshness assertion with a fresh source. County EPIC-LA
  and parcel owner/data-sales rights gates remain separate.
- `maricopa_county_az_planning_zoning_agendas` already exists in
  `candidate_catalog.json`. Its recorded commercial-purpose approval gate and
  separate Assessor/County parcel confirmation requirement remain in force.
  This request does not supply those missing confirmations.
- No exact catalog/candidate/rollout entry was found for the other requested
  labels. Existing metro research containing Vero Beach or East Lansing does
  not establish city filings, parcel coverage or current production ingestion.

No production/API/source request was made for this intake. A catalog match is not
a live-coverage measurement. Current counts and run/freshness receipts must be
verified separately in the authorized workspace.

## Acceptance Order

1. Resolve each governing authority and geographic scope from official evidence;
   keep city, county, township/borough and postal-place identities separate.
2. Qualify supported public access, reuse/attribution, minimal field scope,
   privacy, native identifiers and bounded recurring collection. Do not bypass
   portal restrictions, accept fees or send inquiries without authorization.
3. Admit planning/filing and parcel evidence separately. Retain source lineage,
   observed/collected dates, lifecycle stages, geometry quality and ambiguous
   matches. If TCO is an occupancy stage, preserve it as such, not a new filing.
4. Verify a bounded canary and actual scheduled run, tenant-scoped inventory,
   publisher-date freshness and map behavior before describing a market as live.
5. Prove retail/development signal -> evidence -> nearby parcel -> availability
   evidence -> saved opportunity. Nearby or assessor parcels are not for-sale
   inventory. Investment quality still needs rents, vacancy, leases, capex and
   parcel economics; counts alone are not an investment recommendation.

Next: resolve the Freehold authority, then qualify
unambiguous markets. Existing internal source diagnostics remain owner-only;
preserve mandatory attribution and honest customer-facing coverage labels.
