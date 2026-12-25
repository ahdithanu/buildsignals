import { apiClient } from './client';
import type { DashboardKpis, PipelineSnapshot, TopOpportunity, AiInsight } from '@/types/dashboard';
import type { Signal } from '@/types/activity';
import { mapSignal } from './signals';
import { stageLabels } from '@/lib/formatters';


function mapKpis(raw: any): DashboardKpis {
  return {
    pipelineDeals: raw.active_deals || 0,
    totalDeals: raw.total_deals ?? 0,
    avgDealScore: raw.avg_score == null ? null : Math.round(raw.avg_score),
    pipelineValue: raw.total_pipeline_value || 0,
  };
}

function mapTopOpportunity(raw: any): TopOpportunity {
  const status = (raw.status || 'new').replace(/_/g, '-');
  return {
    id: raw.deal_id || raw.id || '',
    name: raw.name || '',
    market: null,
    assetClass: raw.property_type || '',
    dealScore: raw.score ?? null,
    projectedIrr: null,
    status,
    riskLevel: null,
  };
}

function mapPipelineSnapshot(raw: any): PipelineSnapshot {
  const backendStage = raw.stage || '';
  const frontendStage = backendStage.replace(/_/g, '-');
  return {
    stage: frontendStage,
    label: stageLabels[frontendStage] || stageLabels[backendStage] || backendStage,
    count: raw.count || 0,
    totalValue: raw.total_value || 0,
  };
}

function mapAiInsight(raw: any): AiInsight {
  if (typeof raw === 'string') return {
    title: 'Insight',
    description: raw,
    generatedAt: null,
    timeWindow: null,
    sourceRecords: [],
  };
  return {
    title: raw.title || 'Insight',
    description: raw.description || raw.title || '',
    priority: raw.priority || 'medium',
    generatedAt: raw.generated_at || null,
    timeWindow: raw.time_window || null,
    sourceRecords: Array.isArray(raw.source_records) ? raw.source_records : [],
  };
}


export const dashboardApi = {
  getKpis: async (): Promise<DashboardKpis> => {
    const raw = await apiClient.get<any>('/dashboard/kpis');
    return mapKpis(raw);
  },

  getTopOpportunities: async (): Promise<TopOpportunity[]> => {
    const rawList = await apiClient.get<any[]>('/dashboard/top-opportunities');
    return rawList.map(mapTopOpportunity);
  },

  getPipelineSnapshot: async (): Promise<PipelineSnapshot[]> => {
    const rawList = await apiClient.get<any[]>('/dashboard/pipeline-snapshot');
    return rawList.map(mapPipelineSnapshot);
  },

  getRecentSignals: async (): Promise<Signal[]> => {
    const rawList = await apiClient.get<any[]>('/dashboard/recent-signals');
    return rawList.map(mapSignal);
  },

  getAiInsights: async (): Promise<AiInsight[]> => {
    const rawList = await apiClient.get<any[]>('/dashboard/ai-insights');
    return rawList.map(mapAiInsight);
  },
};
