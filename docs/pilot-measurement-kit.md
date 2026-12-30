# Pilot measurement kit — prepared, not customer-validated

Use the [pilot qualification checklist](pilot-qualification-checklist.md): one Ohio multifamily acquisitions lead reviewing 20–100-unit properties in Columbus/Franklin County. The pilot covers up to 25 customer-provided, permitted properties. This kit prepares measurement only; it contains no customer observations or results and authorizes no outreach, capture, production intake or paid service. The proposed $1,500/30-day assisted pilot remains a price hypothesis, not an agreed price or revenue.

## Agree and freeze before timing

Leave these fields blank until the buyer and reviewer agree them. Preserve the dated protocol, cohort/property IDs, criteria, source-access snapshot, completion checklist and CSV versions with each report.

| Agreement | Value |
| --- | --- |
| Pilot/buyer/reviewer identifiers and permitted cohort reference | |
| Protocol version, criteria and source-access snapshot references | |
| Required-fact and complete-brief checklist references | |
| Original submitted brief-snapshot set and report as-of date | |
| Per-trial active-time cap in minutes | |
| Buyer-agreed complete-brief time threshold | |
| Buyer-agreed error/critical-error and missing-fact thresholds | |
| Buyer-agreed shortlist/usefulness threshold | |
| Agreed commercial terms reference, if any | |
| Training/setup time recorded separately in minutes | |

A complete brief addresses the agreed fit, sources, conflicts/missing facts and manual next steps, with a frozen export/reference. Truthfully recorded unknowns are allowed; inventing a value is not completion. Define a critical factual error before review: for example, one that changes property identity, the suitability/research decision or a material next action. Do not choose tolerances after seeing results.

## Ten timed trials, five matched pairs

Select ten distinct properties from the permitted cohort: five comparable pairs matched **before** assignment on units, geography and expected evidence difficulty. Randomly assign one property in each pair to the existing/manual baseline and the other to BuildSignals-assisted review. Record assignment and order before starting. Counterbalance order as closely as five pairs allow: baseline first in three pairs and assisted first in two, or the reverse, chosen in advance. Avoid prior research on these trial properties; complete tool training on separate examples.

Use the same researcher, starting information, source access, criteria, completion definition and time cap where practical. Record unavoidable differences. Distinct properties reduce direct memory reuse; counterbalancing reduces practice/order effects but does not remove all bias. Repeating the same five properties in both modes introduces carryover and must be disclosed as a different, weaker design—not mixed into this comparison.

Time the whole research-to-submitted-brief workflow, including tool waits, correction and manual research. Pause only for unrelated interruptions, recording minutes and reason. Stop at submission, the agreed cap or abandonment. Never enter zero for an incomplete trial. Freeze the submitted artifact before independent quality review; a later correction gets a new snapshot and must not replace the original result.

## Templates and row rules

- [Research observations](pilot-templates/research-observations.csv): one row per started trial; unique `trial_id`, one property per arm/pair. `arm` is `baseline` or `assisted`; `sequence_in_pair` is 1 or 2. `completion_status` is `submitted`, `time_capped`, `abandoned` or `invalid`. An independent reviewer records `completion_gate_met` and `protocol_valid` as `yes`/`no`; leave pending judgments blank. Record reasons. Errors, missing evidence, exclusions from the buy box and slow software are outcomes, not reasons to invalidate an inconvenient trial.
- [Property evidence audit](pilot-templates/property-evidence-audit.csv): audit all 25 properties as available. One row per `audit_item_id` in a frozen brief. `item_type` is `assertion` or `required_fact`. Assertion outcomes are `correct`, `error`, `unresolved` or `not_reviewed`; severity for an error is `critical` or `noncritical`. Required-fact availability is `supported`, `unknown`, `omitted` or `not_applicable` with a reason. Do not double-count the same assertion/fact within a snapshot. A source link alone does not establish correctness; keep source check date, fact-as-of date and property-match uncertainty separate.
- [Weekly pilot review](pilot-templates/weekly-pilot-review.csv): one `meeting` row per scheduled review and `property` rows for the properties the buyer reviews there, joined by `review_id`. Meeting status is `held`, `cancelled` or `deferred`; property rows record `accepted`, `rejected`, `deferred` or `not_reviewed` shortlist decisions and the buyer's own next action. Renewal/terms fields belong to the meeting row and remain blank until explicitly discussed. Four weekly meetings are the proposed delivery, not a recorded result.

For each report, record the exact frozen brief-snapshot set and as-of date in the report manifest or referenced source protocol: choose one snapshot per property per arm. The primary timed analysis uses the original submitted snapshot. Report original submitted quality separately from corrected follow-ups; corrections never overwrite the original trial result. Never pool original and corrected versions of the same property into assertion-error, required-fact or coverage denominators; name a separate frozen snapshot set for the follow-up report.

Use IDs/references to authorized records rather than copying unnecessary personal information. Preserve original rows in versioned snapshots; explain corrections and link the replacement snapshot. Do not silently erase failed trials or conflicting evidence.

## Report definitions and denominators

| Measure | Definition |
| --- | --- |
| Active minutes | `(stopped_at_utc − started_at_utc) / 60 − unrelated_pause_minutes`; timestamps include UTC offsets. Waiting on the workflow remains included. Training/setup is reported separately. |
| Median complete-brief minutes, by arm | Median active minutes among `submitted` trials with both reviewer gates `yes`. Report the eligible count and **all started trials** for each arm; planned maximum is five per arm. No eligible completions means “not estimable,” not zero. |
| Incomplete/capped trials | Report submitted-but-rejected, time-capped, abandoned, invalid and pending-review counts separately against all started trials by arm. Exclude them from the completion median without hiding their observed time or cap. No imputed completion time. |
| Paired directional difference | Median of `baseline active minutes − assisted active minutes` only for pairs whose two trials meet both gates. Report paired count, at most five, and each arm's median. With this small, non-random customer sample, results are directional—not causal proof or a general market claim. |
| Assertion error rate | Adjudicated `error` assertion rows / (`correct` + `error`) assertion rows. Critical-error rate uses the same denominator with only critical errors in the numerator. Report unresolved/not-reviewed assertion counts and adjudicated/all-assertion coverage separately; pending facts are not silently correct. |
| Required-fact gaps | For required-fact rows, denominator = `supported + unknown + omitted`; report `unknown/denominator`, `omitted/denominator` and their combined fraction separately. Exclude only explained `not_applicable` items. Zero denominator means “not estimable.” A truthful unknown can satisfy brief completeness while remaining an evidence gap. |
| Shortlist acceptance | As of a stated review date, latest buyer decision per distinct property: `accepted / (accepted + rejected)`. Report deferred/not-reviewed counts and reviewed/cohort coverage beside it. Do not count the same property again in each week. |
| Buyer next actions and delivery | Count distinct properties with an explicit buyer-selected next action; report against reviewed properties and cohort size. Record action text/owner/date separately from evidence of completion. Count held meetings by distinct `review_id`, not by property-row count. A selected action is not outreach, a transaction or investment performance. |

Report timed-arm results separately from the full cohort audit. Show counts alongside every percentage; empty or pending fields are unknown. Do not manufacture ROI, investment returns, seller intent or statistical significance. Compare results with the **pre-agreed** thresholds, document buyer feedback and request/record a renewal decision only through separately authorized customer interaction. Instrument preparation, software acceptance, customer acceptance and commercial proof remain different states.


## Decision-impact extension — instrument version 2

Use [research observations v2](pilot-templates/research-observations-v2.csv) for a
new protocol that freezes initial decision/rationale **before** research and the
final decision/rationale afterward. Preserve the original version-1 templates and
any completed rows. Never retroactively fill an initial decision from the final
one. A decision is the buyer's explicit pursue/reject/monitor/not-decided response;
a saved review label is not an acquisition decision. Include the private immutable
decision/export references where available. Baseline-arm decisions can use a
separately frozen authorized record; absence is unknown, not an assumed decision.

Record previously unidentified material information with a source/evidence audit
reference and why the buyer considered it material. An independent fact check is
separate from the buyer's usefulness judgment. Record changed and strengthened
judgments separately as yes/no/unknown; do not infer improvement from a changed
choice or treat agreement as investment success. Report counts against trials
with both dated decisions plus all-started/pending counts; no double-counting
repeated reviews of one property.

Use [weekly review v2](pilot-templates/weekly-pilot-review-v2.csv) meeting rows for
willingness to pay: unasked/interested/declined/conditional, optional buyer-stated
amount/term and authorized evidence reference. This is stated preference until a
real agreement/payment; blank is unknown. Keep the $1,500/30-day hypothesis and
buyer-agreed terms distinct. Zero customer observations are supplied here.

Outreach, customer provisioning, real source capture/intake and external research
publication require separate explicit authorization. These prepared instruments
are not evidence that a customer was contacted or a pilot was completed.
