# Build Signals Docs Hub

This folder collects the current product and data-infrastructure notes for the
permit intelligence pipeline.

## Start Here

- [Shared agent instructions](../AGENTS.md), [current handoff](./agent-handoff.md),
  and [agent onboarding](./agent-onboarding.md)

- [Knowledge graph schema and scaling notes](./knowledge_graph.md)
- [Permit ingestion architecture and dataflow diagrams](./ingestion_architecture.md)
- [Nationwide source coverage and state rollout map](./nationwide_source_coverage.md)
- [Customer ingestion onboarding](./customer_ingestion_onboarding.md)
- [Customer ingestion dispatcher](./customer_ingestion_dispatcher.md)
- [Public API](./public-api.md)
- [Permit ingestion decision log](./permit_ingestion.md)
- [Evidence-linked investigation brief](./investigation-brief.md)
- [Nearby parcel discovery](./nearby_parcel_discovery.md)
- [Planning and meeting intelligence](./planning_intelligence.md)
- [Acquisition Radar](./acquisition_radar.md)
- [Source onboarding decisions](./source_onboarding_decisions.md)
- [Parcel source onboarding decisions](./parcel_source_onboarding_decisions.md)
- Source access request packets:
  [Mississippi MDEQ](./source_access_requests/mississippi_mdeq_permit_activity.md),
  [D'Iberville](./source_access_requests/diberville_ms_council_planning_agendas.md),
  [Biloxi](./source_access_requests/biloxi_ms_development_review_agendas.md)
- [Schema reconciliation release gates and maintenance runbook](./runbooks/schema-reconciliation-release.md)

## Institutional Intelligence

- [PRD capability audit and acceptance roadmap](./institutional-intelligence-roadmap.md)
- [Temporal observations, evidence and historical queries](./temporal-foundation.md)
- [Descriptive permit activity baselines](./activity-baseline.md)
- [Columbus historical-source qualification audit](./columbus-historical-intake.md)

These research foundations do not establish validated investment signals or
complete live market coverage. The linked documents distinguish tested local
functionality from source-qualification and production release gates.

## What This Covers

- Current ingest flow versus the proposed graph-backed flow
- Entity resolution, aliases, evidence, and provenance
- Official-source coverage by state and rollout priority
- Nearby-parcel discovery as phase 2 of opportunity expansion
