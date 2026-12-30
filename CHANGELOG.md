# Changelog

All notable changes to DealSignal are documented here. Format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added
- Docker `ingest` entrypoint for AWS ECS scheduled ingestion tasks
- AWS-first ingestion scheduling docs (`deploy-aws.md` §9)
- Permit activity now shows a measured summary of stored permit records for every state in the signed-in workspace, including records with an unknown state, so people can see where filings actually exist before opening a shorter jurisdiction list. Clicking a state filters that list; the summary can be retried if it fails, refreshed by hand, and refreshes every 60 seconds while the page is in the foreground. ([#299](https://github.com/ahdithanu/buildsignals/pull/299))
- Signed-in users can load the full packaged annual research metro list and a workspace-wide summary of stored permit records grouped by state, including undated and unlocated records. Annual research stays separate from current workspace permit activity, and the measured time is when the query ran, not when a publisher last updated the data. ([#299](https://github.com/ahdithanu/buildsignals/pull/299))
- Signed-in users can build an investigation brief on a permit detail page and download a Markdown copy of that brief. The brief keeps stored facts, source-version differences, company review state, sourced counterevidence, unassessed hypotheses, unknowns, and verification steps separate, and a change that only updates the source timestamp is not treated as project progress. ([#298](https://github.com/ahdithanu/buildsignals/pull/298))

### Changed
- Investment areas now lets people search and page through all 387 packaged annual research metros, 25 at a time, including 360 scored metros and 27 shown without a score. These 387 metros are annual research entries, not 387 live covered cities, and annual inputs, weights, and capture date are unchanged. ([#299](https://github.com/ahdithanu/buildsignals/pull/299))
- Local setup now asks for a currently supported Node.js version and the system libraries needed to build the database driver, so a fresh install matches the patched runtime. ([#298](https://github.com/ahdithanu/buildsignals/pull/298))

### Fixed
- Investment areas no longer limits the metro picker to Ocala and Tampa or opens on Ocala by default, so users can look up any packaged research metro instead of being stuck with those two choices. ([#299](https://github.com/ahdithanu/buildsignals/pull/299))

### Security
- The API container and several backend and frontend dependencies were updated to address known security advisories, without ignoring or suppressing audit findings. ([#298](https://github.com/ahdithanu/buildsignals/pull/298))

## [1.2.0] — 2026-07-31

### Added
- Daily permit ingestion cron (`scripts/daily-ingestion.sh`, Render cron, GitHub Actions)
- Staging Render blueprint (`render-staging.yaml`)
- Uptime probe script and scheduled GitHub workflow (`scripts/uptime-check.sh`)
- Pre-commit CI workflow
- Postmortem template and ops log
- Example Prometheus alert rules
- `infra/uptime.env` and staging deploy runbook

## [1.1.0] — 2026-07-29

### Added
- Enterprise readiness checklist and ops documentation
- Post-deploy smoke test script (`scripts/smoke-test.sh`)
- Frontend CI workflow (lint, typecheck, vitest, build)
- Playwright E2E CI workflow (auth + deal flows)
- Monitoring, staging, and dependabot triage guides

### Fixed
- Refresh cookie path (`/v1/auth`) — auth persists across full-page navigation
- Frontend type errors, test fixtures, and ESLint configuration
- E2E networking via Vite dev proxy for same-origin API calls

### Changed
- `render.yaml`: starter plans, `npm ci` build, CSP enabled
- `package-lock.json` regenerated for Node 20

### Security
- Content-Security-Policy on static frontend
- Export policy gating for parcel boundary geometry (PR #23)

## [1.0.0] — pilot baseline

Initial pilot release: multi-tenant deal platform with auth, RLS, ingestion,
parcel discovery, and underwriting workflows.

[Unreleased]: https://github.com/ahdithanu/cre-deal-intelligence/compare/main...cursor/aws-ingestion-scheduling-9bac
[1.2.0]: https://github.com/ahdithanu/cre-deal-intelligence/compare/v1.1.0...main
[1.0.0]: https://github.com/ahdithanu/cre-deal-intelligence/releases/tag/v1.0.0
