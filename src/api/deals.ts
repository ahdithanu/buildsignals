import { apiClient } from './client';
import type { Deal, CreateDealRequest, UpdateDealRequest, MoveStageRequest, DealListParams } from '@/types/deal';
import type { DealStatus, RiskLevel } from '@/types/common';
import { mapAssumptions } from './assumptions';
import { mapMemo } from './memos';

/** Convert backend snake_case status to frontend hyphenated status */
function mapStatus(raw: string): DealStatus {
  const mapped = (raw || 'new').replace(/_/g, '-') as DealStatus;
  return mapped;
}

/** Convert frontend hyphenated status to backend snake_case */
function unmapStatus(status: string): string {
  return status.replace(/-/g, '_');
}

function financialOutput(value: unknown, multiplier = 1): number | null {
  if (typeof value !== 'number' || !Number.isFinite(value)) return null;
  const result = value * multiplier;
  return Number.isFinite(result) ? result : null;
}

/* eslint-disable @typescript-eslint/no-explicit-any */
export function mapDeal(raw: any): Deal {
  const status = mapStatus(raw.status);
  const outputs = raw.outputs || {};
  const assumptions = raw.assumptions ? mapAssumptions(raw.assumptions) : {
    purchasePrice: 0,
    closingCosts: 0,
    renovationCost: 0,
    exitCapRate: 0,
    holdPeriod: 0,
    rentGrowth: 0,
    vacancy: 0,
    opexRatio: 0,
    ltv: 0,
    interestRate: 0,
    stabilizationMonths: 0,
  };
  const memo = raw.memo ? mapMemo(raw.memo) : {
    executiveSummary: '',
    whyThisDeal: '',
    propertyOverview: '',
    marketOverview: '',
    financialSummary: '',
    risksAndMitigants: '',
    valueCreationPlan: '',
    recommendedAction: '',
  };

  return {
    id: raw.id,
    name: raw.name || '',
    address: raw.address || '',
    market: [raw.city, raw.state].filter(Boolean).join(', '),
    assetClass: raw.property_type || '',
    askingPrice: financialOutput(raw.asking_price),
    noi: financialOutput(outputs.noi),
    dealScore: financialOutput(raw.score),
    projectedIrr: financialOutput(outputs.irr, 100),
    equityMultiple: financialOutput(outputs.equity_multiple),
    riskLevel: (raw.risk_level as RiskLevel) || null,
    status,
    source: raw.source || '',
    broker: '',
    yearBuilt: financialOutput(raw.year_built),
    units: financialOutput(raw.units),
    squareFeet: financialOutput(raw.sq_ft),
    summary: raw.notes || '',
    thesis: '',
    risks: [],
    riskFlags: [],
    nextSteps: [],
    signals: [],
    documents: [],
    assumptions,
    memo,
    activity: [],
    lastUpdated: raw.updated_at || '',
    dueDate: '',
    owner: '',
    cashOnCash: financialOutput(outputs.cash_on_cash, 100),
    subscores: null,
  };
}
/* eslint-enable @typescript-eslint/no-explicit-any */

/** Build the backend request body from a frontend CreateDealRequest-like input */
function buildCreateBody(data: CreateDealRequest): Record<string, unknown> {
  const body: Record<string, unknown> = {
    name: data.name,
    source: data.source,
  };
  if (data.address) body.address = data.address;
  if (data.assetClass) body.property_type = data.assetClass;
  if (data.askingPrice) body.asking_price = data.askingPrice;
  if (data.market) {
    const parts = data.market.split(',').map(s => s.trim());
    body.city = parts[0] || '';
    body.state = parts[1] || '';
  }
  return body;
}

/** Map frontend MoveStageRequest (targetStage or stage) to backend { stage, changed_by } */
function buildMoveStageBody(data: MoveStageRequest): Record<string, string> {
  const frontendStage = data.targetStage || data.stage || 'new';
  return {
    stage: unmapStatus(frontendStage),
    changed_by: data.changed_by || 'user',
  };
}

export interface ScoreExplanation {
  methodology_version: string;
  meaning: string;
  legacy_score: number | null;
  investment_risk_status: 'not_assessed';
  economic_attractiveness_status: 'not_assessed';
  recorded_completeness: { present_fields: string[]; missing_fields: string[]; observed_zero_fields: string[]; evidence_status: string };
  factors: Record<string, { max: number; description: string }>;
}

export const dealsApi = {
  scoreExplanation: (dealId: string): Promise<ScoreExplanation> => apiClient.get(`/deals/${dealId}/score-explanation`),
  list: async (params?: DealListParams): Promise<Deal[]> => {
    const backendParams: Record<string, string | number | boolean | undefined> = {};
    if (params?.status) backendParams.status = unmapStatus(params.status);
    if (params?.search) backendParams.search = params.search;
    if (params?.minScore) backendParams.min_score = params.minScore;
    if (params?.market) backendParams.market = params.market;
    if (params?.assetClass) backendParams.property_type = params.assetClass;

    const rawDeals = await apiClient.get<any[]>('/deals', backendParams);
    return rawDeals.map(mapDeal);
  },

  get: async (dealId: string): Promise<Deal> => {
    const raw = await apiClient.get<any>(`/deals/${dealId}`);
    return mapDeal(raw);
  },

  create: async (data: CreateDealRequest): Promise<Deal> => {
    const raw = await apiClient.post<any>('/deals', buildCreateBody(data));
    return mapDeal(raw);
  },

  update: async (dealId: string, data: UpdateDealRequest): Promise<Deal> => {
    // Map frontend field names to backend snake_case
    const body: Record<string, unknown> = {};
    if (data.name !== undefined) body.name = data.name;
    if (data.address !== undefined) body.address = data.address;
    if (data.askingPrice !== undefined) body.asking_price = data.askingPrice;
    if (data.source !== undefined) body.source = data.source;
    if (data.summary !== undefined) body.notes = data.summary;
    if (data.assetClass !== undefined) body.property_type = data.assetClass;
    // market -> city + state
    if (data.market !== undefined) {
      const parts = data.market.split(',').map(s => s.trim());
      body.city = parts[0] || '';
      body.state = parts[1] || '';
    }

    const raw = await apiClient.patch<any>(`/deals/${dealId}`, body);
    return mapDeal(raw);
  },

  import: (file: File) =>
    apiClient.upload<{ imported: number }>('/deals/import', file),

  enrich: async (dealId: string): Promise<Deal> => {
    const raw = await apiClient.post<any>(`/deals/${dealId}/enrich`);
    return mapDeal(raw);
  },

  score: async (dealId: string): Promise<Deal> => {
    const raw = await apiClient.post<any>(`/deals/${dealId}/score`);
    return mapDeal(raw);
  },

  moveStage: async (dealId: string, data: MoveStageRequest): Promise<Deal> => {
    const raw = await apiClient.post<any>(`/deals/${dealId}/move-stage`, buildMoveStageBody(data));
    return mapDeal(raw);
  },
};
