import type { Deal } from './deal';
import type { Signal } from './activity';

export interface DashboardKpis {
  pipelineDeals: number;
  totalDeals: number;
  avgDealScore: number | null;
  pipelineValue: number;
}

export interface PipelineSnapshot {
  stage: string;
  label: string;
  count: number;
  totalValue?: number;
}

export interface TopOpportunity {
  id: string;
  name: string;
  market: string | null;
  assetClass: string;
  dealScore: number | null;
  projectedIrr: number | null;
  status: string;
  riskLevel: string | null;
  graphConnectedEntities?: number;
  nearbyParcelSearches?: number;
}

export interface AiInsightEvidence {
  record_type?: string;
  id?: string;
  count?: number;
  filter?: string;
  sample_records?: Array<{ record_type?: string; id?: string }>;
}

export interface AiInsight {
  title: string;
  description: string;
  priority?: string;
  generatedAt?: string | null;
  timeWindow?: Record<string, unknown> | null;
  sourceRecords: AiInsightEvidence[];
}
