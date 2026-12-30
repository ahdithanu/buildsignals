import { beforeEach, describe, expect, it, vi } from 'vitest';
import { dashboardApi } from '@/api/dashboard';
import { apiClient } from '@/api/client';
vi.mock('@/api/client', () => ({ apiClient: { get: vi.fn() } }));
describe('dashboard API contracts', () => {
  beforeEach(() => vi.clearAllMocks());
  it('preserves distinct total and active counts without inventing weekly metrics', async () => {
    vi.mocked(apiClient.get).mockResolvedValue({ total_deals: 12, active_deals: 7,
      total_pipeline_value: 1200000, avg_score: 81.75, deals_by_status: { new: 7, closed: 5 } });
    expect(await dashboardApi.getKpis()).toEqual({ totalDeals: 12, pipelineDeals: 7,
      pipelineValue: 1200000, avgDealScore: 82 });
  });
  it('distinguishes an unscored workspace from a measured zero score', async () => {
    for (const [raw, expected] of [[null, null], [0, 0]] as const) {
      vi.mocked(apiClient.get).mockResolvedValue({ total_deals: 0, active_deals: 0,
        total_pipeline_value: 0, avg_score: raw, deals_by_status: {} });
      expect((await dashboardApi.getKpis()).avgDealScore).toBe(expected);
    }
  });
  it('does not fabricate market, IRR or risk from a scored deal', async () => {
    vi.mocked(apiClient.get).mockResolvedValue([{ deal_id: 'deal-1', name: 'Office deal',
      property_type: 'office', asking_price: 1000000, score: 0, status: 'under_review' }]);
    expect(await dashboardApi.getTopOpportunities()).toEqual([{ id: 'deal-1', name: 'Office deal',
      market: null, assetClass: 'office', dealScore: 0, projectedIrr: null,
      riskLevel: null, status: 'under-review' }]);
  });
  it('preserves missing opportunity score as unknown', async () => {
    vi.mocked(apiClient.get).mockResolvedValue([{ deal_id: 'deal-2', name: 'Unscored',
      property_type: null, asking_price: null, score: null, status: 'new' }]);
    expect((await dashboardApi.getTopOpportunities())[0].dealScore).toBeNull();
  });
});
