# Pilot workflow rehearsal — 5–8 minutes

Purpose: demonstrate how an Ohio multifamily acquisitions reviewer turns a
small supplied property list into an evidence-bearing research brief. Use a
local, synthetic reviewer workspace. This script does not authorize or record
a production test, account provisioning, source capture, outreach or deployment.

The six workflow slices are locally accepted and hosted-CI qualified in
[PR #303](https://github.com/ahdithanu/buildsignals/pull/303) at
`a95495bc50dfc67646bfa19fa10e4fe2d9fff662`. The PR remains unmerged; this workflow
is not established as deployed. Intended-customer workspace, production,
real-property accuracy and commercial acceptance remain open. Historical test
results are not a fresh rehearsal result.

## Before recording: pass/fail preflight

Use the exact qualified local candidate and a disposable local database, with
source/external-service requests disabled. Do not point this walkthrough at the
public website or production API. Stop if the environment or data identity is
uncertain; do not substitute a historical screenshot and call it a current pass.

Prepare:

- A local administrator account and an empty shared workspace named
  **Reviewer rehearsal — SYNTHETIC**, plus an isolated second tenant and a
  viewer account for the permission checks. Only local synthetic memberships
  may be changed.
- A unique synthetic account for the on-screen signup. Registration creates
  an **empty private workspace**. The administrator can add this person only
  after registration, with the explicit **Editor** role. This is immediate
  membership management, not an emailed invitation.
- A UTF-8 file made from **Property intake → Download template**. Give it four
  clearly synthetic rows, each with a synthetic source reference/check date:
  one Franklin County, Ohio property with 24 units; one with units missing;
  one with 120 units; and one invalid row missing required state. Use distinct
  addresses/source identifiers and label references **Synthetic fixture — not
  fetched or verified**. Do not use real customer records or source URLs.
- A second synthetic manual claim for the 24-unit property's unit count: 30,
  with a separate synthetic document reference and clearly labeled check date
  and fact-as-of date. It will demonstrate an unresolved difference, not a
  corrected or verified property fact.

Rehearse the full flow separately on desktop and mobile before recording. Mark
PASS only if all of these hold in that local run:

- Registration/login and explicit workspace switching work; the active name and
  role are visible, and a reload retains the selected workspace.
- CSV preview adds no properties; importing adds only valid new rows; a fresh
  preview of the same file reports duplicates and adds no more records. Invalid
  rows retain their row number and reason.
- Saved criteria, review status/note and evidence survive reload. Missing units
  remain unknown; adding evidence does not silently change imported facts or fit.
- Viewer writes are denied and the isolated second tenant cannot read or change
  these records. Do not expose credentials or access tokens in the recording.
- Markdown/JSON briefs match the displayed fingerprint. Changing review/evidence
  in a second local tab makes the old export fail closed; refresh restores export.
- Existing saved deals and underwriting inputs/results are unchanged. Desktop
  and mobile controls remain usable without clipped actions or horizontal overflow.

A failed check is a failed rehearsal: record the step and fix it locally before
presenting that capability. This document itself is not a completed test receipt.

## Timed walkthrough — approximately 7½ minutes

### 0:00–0:35 — Set the scope

Say:

> “BuildSignals helps an acquisitions reviewer organize a supplied property
> list, see what fits their criteria, inspect evidence and unknowns, and export
> a research brief. This is the PR #303 workflow running locally with synthetic
> examples. It is CI-qualified, but not yet merged or production-accepted.”

Keep **SYNTHETIC** visible. Do not describe these examples as available properties,
verified inventory or customer results.

### 0:35–1:40 — Register and enter the writable workspace

Show signup and login. Pause on the new account's empty private workspace.
In the local administrator's separate session, add the now-registered person to
**Reviewer rehearsal — SYNTHETIC** as **Editor**. Return to the reviewer session:
**Settings → Workspace access → Switch workspace**. Show its name and role.

Say:

> “A new account starts empty. A registered reviewer can join an explicitly
> shared workspace with permission to save. The public demo is read-only; it
> does not give a visitor this writable private workflow or copy demo data into
> their account.”

Pass: the intended synthetic workspace and Editor role are active. Do not use
public demo mode to demonstrate saving.

### 1:40–2:50 — Preview, import and prove deduplication

Open **Deal Inbox → Import CSV**. Show the template, select the prepared file
and inspect preview statuses, row numbers and the invalid row's reason. Show
that preview has not added records. Choose **Import new properties**; only the
three valid new rows should appear.

Preview the same file again. Show duplicates, zero eligible new rows and the
disabled import button. Make no additional write attempt. Keep the invalid row
visible; do not silently repair it in the demo.

Say:

> “These are research properties supplied by the user, separate from deals and
> underwriting. Preview does not write. Reimport does not create another copy,
> and invalid or conflicting rows stay explicit.”

Pass: three imported properties, no duplicate creation, and sources/check dates
retained. A stored reference is text; the application has not fetched or verified it.

### 2:50–3:40 — Save a buy box and explain unknowns

From Property intake, enter and **save** Ohio, Franklin County, 20–100 units.
Show the applied criteria/version rather than an unsaved preset. Point to the
24-unit property's **Fit**, missing-unit property's **Unknown**, and 120-unit
property's **Excluded**, with each explanation. Reload to show saved criteria.

Say:

> “Fit means the recorded fields match these saved criteria. Missing units stay
> unknown. This is not a deal grade, investment recommendation or seller-intent
> score.”

Pass: the three explanations reflect the recorded facts and saved version;
editing a draft has not silently changed the applied results.

### 3:40–4:40 — Show sources, differences and missing facts

Open the 24-unit property's evidence. Show the imported source association,
check date and missing facts. Add the prepared 30-unit manual claim with its own
synthetic reference and fact-as-of date. Show both competing values and their
references; do not choose a winner. Show that recorded fit still uses imported
fields. Point out development/financing as **not connected**, not “no activity.”

Say:

> “A source reference and a checked date tell us what was recorded and reviewed;
> they do not independently verify it. Conflicting claims remain visible, and
> a newer note does not overwrite the imported fact or underwriting.”

Pass: both values/sources survive reload, missing facts remain explicit and no
external source is opened or fetched.

### 4:40–5:25 — Record a review decision and reload

Open the property review queue. Change the selected property from **Unreviewed**
to **Follow-up**, add “Resolve unit-count difference from supplied documents,”
and set a date. Save and reload. Then demonstrate **Saved** on another property;
briefly show that **Dismissed** is a retained filterable disposition, not deletion.

Say:

> “This records the team's research decision. Saving does not create a deal or
> alter a calculation. A follow-up date records an intention; it sends no email,
> outreach or automatic reminder.”

Pass: the selected status/note/date persist and other properties' drafts are not
silently overwritten.

### 5:25–6:35 — Export the displayed research brief

Open the property brief. Show recorded fit, evidence and conflicting values,
missing facts, review disposition and suggested next research steps. Export
Markdown and JSON from the displayed fingerprint. Use the prepared second local
tab to change a note; demonstrate that an export of the old view is blocked,
then explicitly refresh and export the updated view.

Say:

> “The export is bound to the content on this screen. If that content changes,
> we refresh instead of silently downloading a different brief. These next
> steps are research prompts, not completed diligence or automated tasks.”

Pass: valid exports retain sources and review context; a stale export is refused.
A fingerprint binds current content—it is not a signature or historical archive.

### 6:35–7:30 — Mobile return visit and close

Use the already rehearsed mobile session in the same synthetic workspace. Show
the saved criteria, reopen the property, reload its saved review, and open/export
the brief using the visible controls. This short return visit supplements the
full mobile preflight; resizing a desktop screenshot alone is not mobile acceptance.

Say:

> “The pilot we want to test is one acquisitions team, 25 properties they are
> permitted to share, and four weekly reviews. We would measure research time,
> missing evidence and the usefulness of the shortlist. We have not established
> those customer outcomes yet.”

Stop the recording. Do not contact anyone, provision a real workspace, import
customer data or change a production environment as part of this rehearsal.

## Claims to keep out of the recording

Do not reuse historical live schedule/cohort/map counts as current facts. Do not
claim fresh ingestion, county-wide coverage, qualified parcel matches, verified
availability, beneficial ownership, automated outreach, integrated loan/permit
evidence, validated Development Velocity or measured customer time savings.
A displayed example, passed CI check or configured image digest does not establish
any of those claims.

Use the [paid-pilot roadmap](paid-pilot-roadmap.md) for the buyer, acceptance order
and commercial hypothesis, and the [publication audit](pilot-workflow-publication-audit.md)
for the exact-head engineering evidence and remaining production/customer gates.
