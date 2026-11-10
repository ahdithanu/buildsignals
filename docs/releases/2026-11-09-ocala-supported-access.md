# Ocala Supported Automated Access Investigation

Research date: November 9, 2026. Read-only, bounded primary-source research.
This writer changed this note and added `scripts/qualify_ocala_gis.py` plus
`tests/test_qualify_ocala_gis.py`. No account, subscription, records request,
email, production mutation, source activation or access-control workaround occurred.

## Decision

**Keep the PDF source on technical hold. Automated GIS reads now work, but
production ingestion and source-use admission are not verified.** The City's published
ArcGIS GrowthManagement service has building and planning project layers with
documented queries. These are separate candidate sources, not alternate URLs
for evading the report site's 403. Layer19 returned61 in both independent local
qualification and the parent's actual-worker count check. Coverage, freshness,
permitted reuse and worker sample/ingestion acceptance remain unverified.
Count61 does not reconcile to the116-permit PDF population.

The supported next inquiry is the City's public-records route, asking for an
existing electronic permit export and the supported recurring delivery/access
method. Do not submit it without the operator's authorization. A one-time
records response would not establish a standing subscription or API contract.

## Evidence And Access Limits

The existing [qualification receipt](2026-11-09-ocala-permit-report-qualification.md)
records successful ordinary browser download and offline reconciliation of one
116-permit PDF, but standard index/PDF HTTP GETs returned403. That is prior
session evidence, not a new scheduled collection in this investigation.

This investigation's web-tool direct opens of the reports page, City Clerk page
and public-records redirect also returned403. Official search-index extracts
were available; they are dated indexed evidence, not fresh worker responses.
The indexed reports listing was older than the downloaded November report, so
its item count/latest date must not replace the local qualification receipt.

### Published Reports And Lookup

- [Official permit reports](https://www.ocalafl.gov/government/city-departments-a-h/growth-management/building/permit-reports/):
  indexed content lists downloadable PDFs. No permit-specific RSS, email
  subscription, CSV export or API documentation was found in the reviewed
  material. This is a bounded negative finding, not proof none exists.
- [Building Services](https://www.ocalafl.gov/government/city-departments-a-h/growth-management/building):
  indexed official guidance describes public eTRAKiT property/permit lookup and
  separate contractor access. ProjectDox email notifications concern applicants'
  own plan-upload/review workflow, not a public permit-report subscription.
  The page lists `building@ocalafl.gov` as a department contact. No message sent.
- [License and Permit Records directory entry](https://www.ocalafl.gov/Home/Components/ServiceDirectory/ServiceDirectory/22/3473):
  publishes the legacy eTRAKiT link. Publication of a lookup link does not establish
  working unattended export, bulk access, authentication rights or a public API.

### Documented Records-Request Mechanism

- [City Clerk](https://www.ocalafl.gov/government/city-departments-a-h/city-clerk):
  indexed official instructions identify the Clerk as the records-request office,
  ask requesters to specify the record and date range, and limit coverage to
  City limits. The current page lists `clerk@ocalafl.gov` and352-629-8266.
- [Official Public Record Request link](https://www.ocalafl.gov/government/public-record-request):
  indexed City content explicitly identifies the destination as
  [Ocala JustFOIA new request](https://ocalafl.justfoia.com/publicportal/home/newrequest).
  A read-only open of that destination returned HTML with no readable text;
  form fields, login requirements, fee terms and submission workflow were not
  verified. No account was created and no form was submitted.

Suggested operator inquiry, not a submitted request: request an existing
electronic export for a specified City-only permit date range, limited to permit
ID/type/subtype, application/issuance dates, native status, site address, parcel
reference and valuation. Exclude contact sections, personal names, mailing
addresses, phone numbers and email addresses. Ask whether an existing CSV/JSON
export, documented API, recurring email attachment or authorized scheduled PDF
download is available; request schema, revision handling, cadence, access limits,
fees if any, and source-use/reuse conditions. None of these options is promised.

### Public ArcGIS Candidate, Not Yet Accepted

The [City's maps directory entry](https://www.ocalafl.gov/Home/Components/ServiceDirectory/ServiceDirectory/32/3473)
describes public mapping applications and local data. Separately, the published
[City GIS Public directory](https://gis.ocalafl.org/arcgis/rest/services/Public)
links to [GrowthManagement FeatureServer](https://gis.ocalafl.org/arcgis/rest/services/Public/GrowthManagement/FeatureServer).
The web tool rendered service metadata identifying the City Planning Department
and public project layers. The later five-row qualification below requested only
allowlisted attributes and centroids; no rows or contact fields were displayed.

| Published layer | Verified metadata from official service pages | Not established |
| --- | --- | --- |
| [19: New Building Projects](https://gis.ocalafl.org/arcgis/rest/services/Public/GrowthManagement/FeatureServer/19) | Polygon feature layer; Query capability; pagination/order-by; limit2000. Fields include OBJECTID, PermitNo, Applied, Description, Subtype, Status, Address, APN, Issued, Expired. | Which permit classes are included; whether IDs are unique; whether all116 report permits appear; update cadence or revision coverage. |
| [20: New Planning Projects](https://gis.ocalafl.org/arcgis/rest/services/Public/GrowthManagement/FeatureServer/20) | Polygon feature layer; Query capability; pagination/order-by; limit2000. ProjectNo, Status, Applied, Approved, ProjectName, PID, Description, Units, SqFt, ProjectType. Applied/Approved are string fields. | Date formats and meanings; category coverage; freshness; whether this is a complete planning intake. |

Both layer pages leave their description/copyright fields blank; the service
copyright attribution is not a verified commercial-reuse license. Neither layer
advertises historical-moment support or a sync change feed. Native statuses need
explicit interpretation; neither a report title nor a project-layer name proves
approval. Polygons are not verified for-sale parcels. Free-text descriptions
require privacy review before any retained sample or ingestion.

Initial November9 aggregate-only access checks attempted the documented `/19/query` and
`/20/query` operations with `where=1=1`, `returnCountOnly=true`, `f=json`
(and `returnGeometry=false` on the initial pair). Web-tool query opens were
unavailable. Standard `RetryingHttpClient(timeout=15,max_retries=0)` requests
failed; the inspected error was DNS lookup failure for `gis.ocalafl.org` in this
restricted execution environment. These initial checks obtained no counts;
**the DNS failure was environment-specific and is superseded for layer19 by
the successful local and actual-worker receipts below.** Layer20 was not retested.
No token, guessed endpoint, TLS relaxation, DNS override or identity change used.

### Successful Layer19 Follow-Up

Parent-reported ordinary HTTP count query returned61 without an API error.
Actual worker logs also verified standalone task
`cf89066b9b31417db0b36e5873ab4343`, using the existing Texas task-definition
revision4: GIS count HTTP200/count61/no API error; report index403 and PDF403.
Parent subsequently verified STOPPED, container exit0. No database access;
this is not scheduled-ingestion acceptance. Current image digest was
`sha256:de6dcaad61014d4702b62c532a638a1fba060fa949ea561cdb7f00c961ba8854`.

This writer independently ran the new qualifier via ordinary escalated HTTPS:
one metadata GET, one count GET and exactly one five-row sample GET, with each
response bounded to1 MB, timeout20 seconds and zero retries. Metadata validated
the polygon layer, allowlisted fields, pagination and centroid support. The
existing ArcGISConnector requested OBJECTID, PermitNo, Applied, Subtype, Status,
APN, Issued and Expired only; order OBJECTID ascending, limit5, outSR4326 and
returnCentroid. Raw polygons were discarded; no Description/address/contact
attributes were requested. No row payloads were printed or saved.

| Aggregate measurement | Result |
| --- | --- |
| Provider count | 61 |
| Sample rows / distinct nonempty permit IDs | 5 / 5 |
| Nonempty APN / subtype / native status | 5 / 5 / 5 |
| Valid WGS84 centroids | 5 |
| Sample application date range | 2025-07-30 through2025-08-12 |
| Sample issuance date range | 2025-09-16 through2025-10-07 |
| Sample expiration date range | 2026-08-04 through2027-01-19 |
| Live layer description / copyright populated | No / No |

Sample SHA256:
`69c6e713516b26f5b6855c0b89cd6cb4bf44a5754096c62931825a9251ccd28e`.
Two additional aggregate-only ordinary GETs applied a window from October 10,
2026 inclusive through November 10 exclusive. Both `Applied` and `Issued` counts
were zero without an API error. This does not establish publisher update time or
all-source staleness, but it fails to demonstrate recent application/issuance
coverage. The November 1-7 PDF's 116 permits must not be substituted with these
61 GIS projects or called reconciled with them.
The sample is ID-ordered, not a freshness census; these dates do not establish
that all61 rows are stale or current. Future expiration dates do not establish
recent applications. Derived centroids are not verified parcel/site matches.
No native status text or coordinate pair was logged, and no approval stage was
inferred. This curated project inventory is not established as the weekly
report's complete permit universe. Empty layer rights metadata and general City
service attribution do not establish commercial-reuse permission.

The qualifier defaults to zero network requests and an inactive, rights-unverified
definition. It never writes to a database/catalog. Final verification:12 synthetic
tests passed; scoped Ruff and whitespace checks passed. This is technical
qualification, not source activation or production collection.

## Precise Next Path And Release Gates

1. Operator authorizes the narrow records/access inquiry above, or obtains a
   documented City-supported export/access contract through the published route.
   Keep any fees, credentials, new accounts and external messages separately gated.
2. Alternatively qualify the two published GIS layers as new candidates: verify
   bounded allowlisted samples from the actual worker network (layer19 count
   has now passed), source identity, rights/privacy scope and date semantics.
   Measure full-scope date extrema/recency separately from the ID-ordered sample.
   Do not use the GIS source to claim the blocked weekly-report feed is working.
3. Reconcile building-layer coverage against the116-ID report locally without
   retaining contact data. Measure missing/duplicate IDs and relevant dates;
   define older-record revision reconciliation and unknown geometry explicitly.
4. After source review and separate deployment/activation authorization, build
   the reviewed worker image. Run a bounded canary, a real scheduled invocation,
   and an idempotent rerun in the intended tenant. Require exit0, completed status,
   zero rejects, provider/seen/stored identity reconciliation and retained evidence.
   Check API visibility; require map visibility only for validated coordinates.
5. Only after those receipts promote the applicable source to live. An enabled
   schedule, rendered metadata page, browser download or offline parser test
   alone does not pass operational acceptance.

No permit-specific RSS/email subscription or open-data export contract was
verified in the reviewed official material. No permission was inferred from
public visibility, search indexing, a general contact address or vendor capability.
