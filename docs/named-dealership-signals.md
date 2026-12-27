# Named Dealership Project Candidates

## Local Decision, November29

The retained Raleigh filing ASR-0076-2026 names
`DSLC - FRED ANDERSON KIA OF RALEIGH` at8919GlenwoodAve, with status
`In Review` and an official point. Its narrow allowed projection contains no
retail-use label. The existing detector therefore requires two prerequisites
before this filing can enter the existing opportunity/nearby-parcel workflow:
a shipped company definition and defensible named-project context.

Add only `Fred Anderson Kia`, category `vehicle_dealership`, with its full
three-word alias. Do not add generic `Kia`, inferred subsidiaries, corporate
scale, owners, contacts, property facts or a claimed store opening. The inherited
`national_retail` cohort is a UI grouping that already includes regional firms;
this new definition deliberately leaves scale unknown.

The new `named-dealership-project-v1` rule admits a reviewable candidate only
when all conditions hold:

- The existing stage, active-location and terminal-status safeguards pass.
- The cohort is `national_retail`, category is `vehicle_dealership`, and stage
  is `pre_approval`.
- The full normalized display name equals an alias of at least three words.
  Use display-name normalization, not entity normalization that drops `Group`.
- Normal retail context is absent; otherwise the existing v2 path and any
  future-opening provenance remain unchanged.
- The alias occurs with word boundaries in the structured project name, with
  no former/neighbor/near/adjacent/negative tokens or existing negative phrases.
  Negative phrases anywhere in that project name also block the exception, so
  intervening wording such as "next to the dealership site of" cannot identify
  the neighboring project as the dealership.
- Existing confidence, minimum-field-match, source-evidence and candidate-review
  rules still apply. Owner/applicant/contractor/description-only text cannot
  supply this exception's project context.

Record `named_dealership_project` as the rule rather than claiming the source
contained `retail_context`. Existing brand-alias-v2 behavior is unchanged for
ordinary retail matches. Confidence remains a heuristic, not calibrated human
ground truth or an LLM result. This does not infer zoning or permitted uses.

The lifecycle regression also exposed invalidating early returns that skipped
candidate retraction. They now use the same existing retraction routine as the
normal path: only unreviewed candidates retire; confirmed/dismissed human decisions,
first evidence and historical graph evidence are preserved. Invalid stage and lost
location tests cover ordinary retail as well as the new dealership case.

## Verification And Release Gates

The tests use synthetic CSV transport with the observed public project text;
those are regression fixtures, not live-data or production receipts. Run the
focused regression suite without model credentials:

```sh
OPENROUTER_API_KEY= REDIS_URL= python -m pytest -q tests/test_named_dealership_signals.py tests/test_brand_catalog_cohorts.py tests/test_brand_intelligence.py tests/test_brand_backfill.py tests/test_company_catalog.py tests/test_recurring_company_catalog.py tests/test_permit_activity_scores.py tests/test_investment_areas.py
```

No source request, catalog synchronization, worker activation or release follows
automatically from a catalog edit. This change does not backfill existing records
or establish live parcel coverage. Production reprocessing is a separate operation.

No API/schema/interface or shared geometry-transform changes are required by
this slice. A general unbranded-filing opportunity path is an alternative, but
it would widen the product contract beyond this existing company workflow.
