# Guided acquisitions pilot

The private customer UI has two main destinations: **Review Properties** and
**Saved Shortlist**. Other tools are available under **More tools** on desktop
and mobile. Coverage remains available at `/coverage`; the previous property
review, intake, criteria, evidence and brief URLs continue to work.

## Starting and resuming

Signup creates a private workspace using the existing registration flow. At `/`,
editors and administrators with no imported properties see the setup guide;
workspaces with properties open property review. Viewers open read-only review.
`/onboarding` is available whenever someone wants to revisit setup.

The guide confirms the current workspace, links to saved buying criteria, guides
CSV preview/import, then opens the first property review. Progress reflects saved
workspace data, including reviews recorded by teammates; it is not a per-user
activity log. Six bounded existing reads confirm membership, criteria, property
presence and whether a saved/dismissed/follow-up review exists. There is no browser
completion flag, new table or migration. Loading/error states do not assume
completion. Workspace/session changes discard old UI state.

The criteria/import screens offer **Continue setup**. Returning resumes the first
incomplete step. Refreshing saved progress uses the latest server completion bits;
completed steps remain accessible with keyboard navigation and Back.

## Review and shortlist

`/review-properties` initially shows unreviewed properties. Users can inspect
recorded fit and missing/conflicting facts on demand, save, dismiss or mark a
manual follow-up. Optional note/date controls are collapsed until requested.

`/shortlist` requests saved and follow-up server pages separately. It never
filters one partial page of all properties to manufacture a shortlist. Existing
version checks, concurrency conflicts and explicit draft-discard/refresh behavior
remain in place. Viewers can read shared properties, but cannot save decisions.
Brief exports retain their existing snapshot-binding checks.

These changes do not create deals, change underwriting, verify sources, collect
public records or send reminders/outreach. Imported facts and fit remain research
inputs requiring review. No prediction, seller intent or real-customer time saving
has been established by synthetic tests.

## Local checks

Use the existing frontend scripts for lint, typecheck, unit tests and build.
The guided browser suite uses generated properties and existing local disposable
API fixtures; enable `RUN_GUIDED_PILOT_E2E=1` and the six existing pilot flags in
`e2e/playwright.config.ts`. `RUN_GUIDED_LAYOUT_E2E=1` enables additional narrow and
intermediate viewport cases. Tests must use fresh owned local servers, never a
production API. The source E2E fixture also includes a previously retained public
records demo fixture; no new source capture is performed.

## Release acceptance

Local checks do not establish hosted or production acceptance. Refer to the
current pull request's exact-head checks for hosted results. PR316's older hosted
checks and exact-image qualification do not automatically qualify this changed
frontend. Production/customer acceptance and real-property/commercial evidence
remain separate gates; CI success does not authorize merging or deployment.
