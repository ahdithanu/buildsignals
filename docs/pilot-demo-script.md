# Private acquisitions pilot demonstration

Use a disposable local environment with synthetic records and no source/provider
requests. Do not provision or use a real customer/production workspace without
separate authorization. The candidate is based on PR303, with new local decision
history; it is not evidence that these changes are deployed. See the current
[acceptance matrix](defensibility-acceptance.md).

1. Register a synthetic reviewer. Show the empty private workspace. In a separate
   synthetic admin session, add that registered user as Editor to a shared synthetic
   workspace. Log in, switch explicitly and reload to show the correct workspace.
2. Import a four-row synthetic CSV through preview: 24 units, unknown units,
   120 units and a missing-state invalid row. Show no preview writes, three imports,
   the invalid row/reason and a duplicate repreview with zero eligible new rows.
3. Save an Ohio/Franklin County 20–100-unit buy box. Show fit, unknown and exclusion.
   These are stated criteria, not a return/risk model.
4. Add a clearly synthetic competing 30-unit assertion for the 24-unit property,
   with document reference, check date and fact-as-of date. Show both values and
   missing facts. Do not choose a winner or silently overwrite imported facts.
5. Open review. Enable explicit acquisition-decision capture, load the evidence
   basis, select monitor and record rationale/thesis/reason codes. Save the property;
   explain that saved workflow status and explicit acquisition intent are separate.
6. Load decision history. Show actor/time, method, capture mode and fingerprint.
   Export the original JSON/Markdown. A second synthetic session changes evidence;
   attempt saving against the old basis and show the 409 with draft preserved.
7. Refresh the basis and record a correction/reject decision referencing the earlier
   event. Export the original again: its bytes and hash remain unchanged. New
   evidence does not rewrite what was captured for the original decision.
8. Show a current source-bearing property brief and its missing/contradictory evidence.
   Demonstrate viewer write denial/outsider isolation separately, with no auth forms,
   passwords, tokens or trace data in shared screenshots. Existing underwriting
   inputs/results remain unchanged; legacy scores are not investment verdicts.

Rehearse desktop and mobile. Verify export downloads, stale-write refusal and
correct workspace before presenting. A failed assertion is a failed rehearsal.
Automated synthetic timings are not customer research-time savings.

For customer qualification, freeze initial/final buyer decisions and rationales,
research time, source/evidence quality, material new information and buyer-reported
changed/strengthened decisions using the existing [measurement kit](pilot-measurement-kit.md).
Keep buyer willingness to pay separate from an agreement/payment and renewal. The
proposed $1,500/30-day price remains a commercial hypothesis.
