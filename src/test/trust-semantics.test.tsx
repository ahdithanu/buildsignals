import { describe, expect, it, vi } from 'vitest';
import { render, screen, act } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { mapDeal, dealsApi, type ScoreExplanation } from '@/api/deals';
import { DealScoreBadge } from '@/components/DealBadges';
import { ScoreExplanationPanel } from '@/components/ScoreExplanationPanel';
import { formatCurrency } from '@/lib/formatters';
vi.mock('@/contexts/AuthContext', () => ({ useAuth: () => ({ organizationId: 'synthetic-org', user: { id: 'synthetic-user' } }) }));

it('keeps missing score, price, size, date and legacy band unknown', () => {
  const result = mapDeal({ id: 'synthetic' });
  expect([result.dealScore, result.askingPrice, result.units, result.squareFeet, result.yearBuilt, result.riskLevel]).toEqual([null, null, null, null, null, null]);
  expect(formatCurrency(result.askingPrice)).toBe('Unknown');
});
it('preserves observed zero inputs and scores', () => {
  const result = mapDeal({ score: 0, asking_price: 0, units: 0, sq_ft: 0, year_built: 0 });
  expect([result.dealScore, result.askingPrice, result.units, result.squareFeet, result.yearBuilt]).toEqual([0, 0, 0, 0, 0]);
  expect(formatCurrency(result.askingPrice)).toBe('$0');
});
it('does not render missing score as a numeric zero', () => {
  render(<DealScoreBadge score={null} />);
  expect(screen.getByText('Not scored')).toHaveAttribute('title', expect.stringContaining('not assessed'));
});
it('shows explicit missingness and genuine zero separately from investment risk', async () => {
  const data: ScoreExplanation = { methodology_version: 'legacy-deal-rubric-v1', meaning: 'Recorded-input rubric', legacy_score: 0,
    investment_risk_status: 'not_assessed', economic_attractiveness_status: 'not_assessed',
    recorded_completeness: { present_fields: ['noi'], missing_fields: ['dscr'], observed_zero_fields: ['noi'], evidence_status: 'recorded_not_independently_verified' },
    factors: { noi_positive: { max: 15, description: 'Positive NOI' } } };
  vi.spyOn(dealsApi, 'scoreExplanation').mockResolvedValue(data);
  render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false}}})}><ScoreExplanationPanel dealId="synthetic" /></QueryClientProvider>);
  expect(await screen.findByText('Legacy rubric: 0/100')).toBeVisible();
  expect(screen.getByText(/Investment risk and economic attractiveness are not assessed/)).toBeVisible();
  const details = screen.getByText('Inputs, completeness and methodology');
  details.click();
  expect(screen.getByText('Missing fields: dscr')).toBeVisible();
  expect(screen.getByText('Observed zero values: noi')).toBeVisible();
});
describe('invalid numeric inputs remain unknown', () => {
  it.each([NaN, Infinity, '0', false])('rejects %s without coercing it to zero', value => {
    const result = mapDeal({score:value, asking_price:value});
    expect(result.dealScore).toBeNull(); expect(result.askingPrice).toBeNull();
  });
});

it('refreshes explanation under the existing deal-detail invalidation prefix', async () => {
  const client = new QueryClient({defaultOptions:{queries:{retry:false}}});
  const base = { methodology_version:'legacy-deal-rubric-v1', meaning:'Recorded inputs', legacy_score:0,
    investment_risk_status:'not_assessed' as const, economic_attractiveness_status:'not_assessed' as const,
    recorded_completeness:{present_fields:[],missing_fields:['noi'],observed_zero_fields:[],evidence_status:'recorded'}, factors:{} };
  vi.spyOn(dealsApi,'scoreExplanation').mockResolvedValueOnce(base).mockResolvedValue({...base,legacy_score:10});
  render(<QueryClientProvider client={client}><ScoreExplanationPanel dealId="updated" /></QueryClientProvider>);
  expect(await screen.findByText('Legacy rubric: 0/100')).toBeVisible();
  await act(async () => { await client.invalidateQueries({queryKey:['deals','detail','updated']}); });
  expect(await screen.findByText('Legacy rubric: 10/100')).toBeVisible();
});
