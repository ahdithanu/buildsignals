# Big-box mention inventory

Measured `2026-11-10T04:06:34.419089+00:00` (November 9 Pacific). Read-only
production customer-workspace audit. **10,466 active filing records scanned;
31 configured big-box/large-format brands checked; 12 brands mentioned in 41
filing records; 22 of those records have coordinates.**

| Brand | Filing records | Geocoded | Observed states |
|---|---:|---:|---|
| Walmart | 14 | 11 | AZ, FL, TX |
| Ross Dress for Less | 6 | 0 | FL |
| DICK'S Sporting Goods | 5 | 5 | AZ |
| The Home Depot | 4 | 1 | FL |
| Costco | 3 | 2 | FL, OH |
| HomeGoods | 2 | 0 | FL |
| IKEA | 2 | 0 | OH |
| Academy Sports + Outdoors | 1 | 1 | TX |
| Floor & Decor | 1 | 1 | TX |
| PetSmart | 1 | 0 | TX |
| Sam's Club | 1 | 0 | FL |
| Target | 1 | 1 | AZ |

## Meaning And Method

These are **mentions, not verified accounts, customers, store counts, new openings
or confirmed expansions**. Multiple filings can describe one address; a filing
can concern a remodel or reference an existing location. Do not infer property
availability, project uniqueness or approval from the brand name.

`scripts/brand_inventory.py` scans normalized project name, description, proposed
use and occupancy type. It uses current catalog aliases, token boundaries,
existing negative-reference checks, required context and minimum-field guards
(including Target's two-field/context rule). It does not inspect personal contact
fields, change detector thresholds, write matches or call an LLM. It is a
conservative diagnostic, not the production expansion detector: it deliberately
does not require an approved record to satisfy a future-opening signal. Counts
therefore must not be presented as reviewed expansion matches.

Scope excludes the separate demo, local Columbus research snapshots, inactive
records and planning-table documents. Shared permit-table storage also includes
non-building activity: PetSmart's mention is in the Texas sales-tax-location
source. Geographic/coordinate counts are source observations, not survey accuracy.
Configured brands outside the explicit large-format selection are not counted;
absence from this report does not prove no brand exists in the source data.

Structured production tables remain **0 brand profiles, 0 brand matches, 0
confirmed brand matches**. This missing catalog/backfill materialization must be
fixed separately; zero structured rows does not mean zero retailer mentions.

## Known BJ's Coverage Gap

The user challenged BJ's absence using previously supplied cities. Saved source
notes explicitly identify D'Iberville, MS (`diberville_ms_council_planning_agendas`)
and Mesquite, TX (`mesquite_tx_planning_zoning_agendas`). Those are planning-source
research leads, not rows established by this permit-table audit. Both candidates
remain `legal_hold` in the catalog and were not part of the regional activation.
D'Iberville's recorded restriction is explicit commercial-use/copying permission;
Mesquite has technical canary evidence but recorded commercial-scope approval is
unresolved. This report is not a fresh legal determination or rights clearance.

A separate reproducible alias defect also exists: the original catalog required
`BJ's Wholesale Club` or `BJs Wholesale Club`, neither of which matches the saved
Mesquite wording `BJ's Wholesale and Fueling`. Added narrower wholesale-only
variants locally with a regression excluding `BJ's Restaurant & Brewhouse`.
This local alias change is not yet deployed or seeded into production. No record
has been fabricated or auto-confirmed to fill the gap.

A subsequent read-only production check using both broader wholesale aliases
confirmed **neither target source is registered**, and found **0 permit mentions
and 0 planning mentions**. Thus the missing source intake is a real blocker even
after fixing the alias. Audit task `ae0495a26ab64fa2960cc1cf804d4f83`; no source
rows were emitted. The first planning check failed because the deployed legacy
PlanningRecord lacks the local model's active flag; corrected check scans all
tenant planning rows rather than assuming that flag exists.

Known targets must appear as explicitly uncovered/research-only leads in
acceptance documentation; absence from ingested inventory is not evidence that
the brand/project is absent. This finding corrects the earlier report's scope.

## User-Supplied Target Universe

Subsequent explicit BJ's targets: Lecanto FL, Sebring FL, Irving TX, North
Carolina and Mississippi. Preserve this list as acceptance cases, not fabricated
production records. Official company source supplied by user:
https://www.bjs.com/membership/new-clubs/ . On November 9 the page lists Selma NC
and Texas cities including Mesquite, Grand Prairie, Waxahachie, Southwest Fort
Worth and Forney; this does not verify a separate Irving location. BJ's official
Lecanto page, https://www.bjs.com/cl/lecanto/0276/ , identifies 3503 W Norvell
Bryant Hwy, Lecanto FL34461; its separate founding-membership page describes a
winter opening. Preserve company-announced, open and permit-verified evidence as
different states. Sebring/Irving and the exact NC/MS targets need their own
primary-source acceptance; do not silently substitute a nearby city.

The user also supplied Progressive Grocer's 2026 PG100 overview. Publisher:
https://progressivegrocer.com/pg-100-2026-ranking-top-food-retailers . Search-visible
publisher text matches the supplied overview; direct full-page fetch returned
403, so the complete 100-row ranking was not acquired or imported. This is a
proposed retailer-priority universe, not measured product coverage. The 31-brand
large-format diagnostic is NOT a full PG100/company-account inventory.
Separate parent companies, operating banners, physical stores, fuel sites,
fulfillment/distribution and digital operations. Do not use a sales ranking as
evidence of a new location or as a growth/investment score. Ownership changes
require dated, sourced relationships rather than erasing historical banners.

Audit task: `712a6b153d2d446884cafe1c5b2dcee2`; aggregate log in
`/ecs/dealsignal-migrate`, stream
`migrate/migrate/712a6b153d2d446884cafe1c5b2dcee2`. The initial launch exceeded
ECS's override-size limit and did not run. Retry used compressed public code and
catalog definitions; the database transaction was explicitly read-only. No source
rows, address strings, personal contacts or credentials were emitted.
