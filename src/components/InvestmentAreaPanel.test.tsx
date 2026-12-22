import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { ApiError, apiClient } from '@/api/client';
import { investmentAreasApi, type InvestmentAreaMetrosResponse, type InvestmentAreaResponse } from '@/api/investmentAreas';
import { InvestmentAreaPanel } from './InvestmentAreaPanel';

let auth = { organizationId: 'org-a', user: { id: 'user-a' }, role: 'viewer', isAuthenticated: true, isLoading: false };
vi.mock('@/contexts/AuthContext', () => ({ useAuth: () => auth }));

const fixture: InvestmentAreaResponse = {
  model_version: 'metro-research-v0.3', input_mode: 'release_reference', status: 'research', year: 2025,
  captured_at: '2026-11-09T12:00:00Z', snapshot_id: 'test-snapshot', cohort_size: 50,
  market: { cbsa: '36100', name: 'Ocala', score: 0.7, momentum_percentile: 0.8,
    supply_percentile: 0.6, price_momentum_2yr: 0.04, supply_surge: 0.1,
    population_growth_1yr: null, net_migration_per_1000: null },
  local_evidence: { records: 2, geocoded: 1,
    sources: [{ id: 'local', name: 'Public local records', records: 2, context_only: true, last_collected_at: null }],
    geography_match: 'declared_source_scope', is_complete_metro_inventory: false },
  investment_quality: { status: 'insufficient_data', missing: ['rent_yield', 'vacancy'] },
  provenance: [{ label: 'Public records', captured_at: '2026-11-09T12:00:00Z', period: '2025' }],
  limitations: ['Research snapshot; no expected-return validation.'],
};
const catalogue: InvestmentAreaMetrosResponse = {
  model_version: fixture.model_version, input_mode: 'release_reference', year: fixture.year,
  captured_at: fixture.captured_at, cohort_size: fixture.cohort_size,
  metros: [{ cbsa: '36100', name: 'Ocala', score: .7 }, { cbsa: '45300', name: 'Tampa', score: null }],
};

beforeEach(() => {
  auth = { organizationId: 'org-a', user: { id: 'user-a' }, role: 'viewer', isAuthenticated: true, isLoading: false };
  vi.spyOn(investmentAreasApi, 'metros').mockResolvedValue(catalogue);
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

function setup() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
  const view = <QueryClientProvider client={client}><InvestmentAreaPanel /></QueryClientProvider>;
  return { ...render(view), client };
}
async function selectMetro(cbsa = '36100') {
  await screen.findByRole('button', { name: 'Ocala (36100)' });
  fireEvent.change(screen.getByRole('combobox', { name: 'Metro' }), { target: { value: cbsa } });
}

it('requests a five-digit CBSA through the authenticated API client', async () => {
  const get = vi.spyOn(apiClient, 'get').mockResolvedValue(fixture);
  expect(await investmentAreasApi.get('36100')).toEqual(fixture);
  expect(get).toHaveBeenCalledWith('/investment-areas', { cbsa: '36100' });
  await investmentAreasApi.get('45300');
  expect(get).toHaveBeenLastCalledWith('/investment-areas', { cbsa: '45300' });
  expect(() => investmentAreasApi.get('123')).toThrow('five-digit');
  expect(get).toHaveBeenCalledTimes(2);
});

it('renders explicitly selected research, null metrics and reference dates without local-evidence or return claims', async () => {
  vi.spyOn(investmentAreasApi, 'get').mockResolvedValue(fixture);
  setup();
  await selectMetro();
  expect(await screen.findByText('Investment quality unavailable')).toBeInTheDocument();
  for (const label of ['Population growth (1 yr)', 'Net migration per 1,000']) {
    expect(within(screen.getByText(label).parentElement!).getByText('Unavailable')).toBeInTheDocument();
  }
  expect(screen.getByText(/not an expected return/i)).toBeInTheDocument();
  expect(screen.getByText(/rent yield, vacancy/)).toBeInTheDocument();
  expect(screen.queryByText('Local evidence')).not.toBeInTheDocument();
  expect(screen.queryByText(/2 records \| 1 geocoded/)).not.toBeInTheDocument();
  expect(screen.queryByText('Public local records')).not.toBeInTheDocument();
  fireEvent.click(screen.getByText('Data and limitations'));
  expect(screen.queryByRole('link')).not.toBeInTheDocument();
  expect(screen.getByText('Public records')).toBeInTheDocument();
  expect(screen.getAllByText(/Newer releases are not checked here/)).toHaveLength(2);
  expect(screen.getByText(/Period: 2025/)).toBeInTheDocument();
  expect(screen.getByRole('meter', { name: 'Research score' })).toHaveAttribute('value', '0.7');
});

it('shows loading and hides previous metro and tenant data while new requests are pending', async () => {
  const get = vi.spyOn(investmentAreasApi, 'get').mockResolvedValue(fixture);
  const { rerender, client } = setup();
  await selectMetro();
  await screen.findByText('Investment quality unavailable');
  get.mockImplementation(() => new Promise(() => {}));
  fireEvent.change(screen.getByRole('combobox', { name: 'Metro' }), { target: { value: '45300' } });
  expect(screen.getByRole('status')).toHaveTextContent('Loading metro research');
  expect(screen.queryByText('Investment quality unavailable')).not.toBeInTheDocument();
  await waitFor(() => expect(get).toHaveBeenLastCalledWith('45300'));
  get.mockResolvedValueOnce(fixture);
  fireEvent.change(screen.getByRole('combobox'), { target: { value: '36100' } });
  await screen.findByText('Investment quality unavailable');
  auth = { ...auth, organizationId: 'org-b' };
  rerender(<QueryClientProvider client={client}><InvestmentAreaPanel /></QueryClientProvider>);
  expect(screen.queryByText('Investment quality unavailable')).not.toBeInTheDocument();
  expect(screen.getByRole('status')).toHaveTextContent('Loading metro research');
});

it('shows a 503 error and retries on demand', async () => {
  const get = vi.spyOn(investmentAreasApi, 'get')
    .mockRejectedValueOnce(new ApiError('Unavailable', 503)).mockResolvedValue(fixture);
  setup();
  await selectMetro();
  expect(await screen.findByRole('alert')).toHaveTextContent('temporarily unavailable');
  expect(get).toHaveBeenCalledTimes(1);
  fireEvent.click(screen.getByRole('button', { name: 'Retry' }));
  await screen.findByText('Investment quality unavailable');
  fireEvent.click(screen.getByRole('button', { name: 'Refresh investment areas' }));
  await waitFor(() => expect(get).toHaveBeenCalledTimes(3));
});

it('does not fetch without an authenticated workspace', () => {
  auth = { ...auth, isAuthenticated: false };
  const get = vi.spyOn(investmentAreasApi, 'get');
  setup();
  expect(get).not.toHaveBeenCalled();
  expect(investmentAreasApi.metros).not.toHaveBeenCalled();
  expect(screen.queryByRole('combobox', { name: 'Metro' })).not.toBeInTheDocument();
  expect(screen.getByText(/Sign in to a workspace/)).toBeInTheDocument();
});

it('shows available demand context without inventing an unavailable ranking', async () => {
  vi.spyOn(investmentAreasApi, 'get').mockResolvedValue({ ...fixture, status: 'insufficient_data',
    market: { ...fixture.market, score: null, momentum_percentile: null, supply_percentile: null,
      price_momentum_2yr: null, supply_surge: null, population_growth_1yr: .03 } });
  setup();
  await selectMetro();
  expect(await screen.findByText('Insufficient aligned price and supply history')).toBeInTheDocument();
  expect(screen.getByText('Research score').parentElement).not.toHaveTextContent('/ 1');
  expect(screen.queryByRole('meter')).not.toBeInTheDocument();
  expect(screen.getByText('3%')).toBeInTheDocument();
});

it('does not present an unmapped metro as zero local inventory', async () => {
  vi.spyOn(investmentAreasApi, 'get').mockResolvedValue({ ...fixture,
    local_evidence: { records: 0, geocoded: 0, sources: [], geography_match: 'unmapped',
      is_complete_metro_inventory: false } });
  setup();
  await selectMetro();
  await screen.findByText('Investment quality unavailable');
  expect(screen.queryByText('Local evidence')).not.toBeInTheDocument();
  expect(screen.queryByText('0 records | 0 geocoded')).not.toBeInTheDocument();
});

it('defaults to the full dynamic catalogue with null scores and no automatic detail fetch', async () => {
  const get = vi.spyOn(investmentAreasApi, 'get');
  setup();
  const list = await screen.findByRole('list', { name: 'Research metros' });
  expect(within(list).getAllByRole('listitem')).toHaveLength(2);
  for (const button of within(list).getAllByRole('button')) {
    expect(button).toHaveClass('min-h-9', 'min-w-9', 'text-left');
  }
  expect(within(list).getByText('Research score: Unavailable')).toBeVisible();
  expect(within(list).getByText('Research score: 0.7 / 1')).toBeVisible();
  expect(screen.getByRole('combobox', { name: 'Metro' })).toHaveValue('');
  expect(screen.getByText(/Annual reference \| 2025 \| Captured 11\/9\/2026/)).toBeVisible();
  expect(get).not.toHaveBeenCalled();
});

it('searches the whole catalogue and paginates 25 rows, resetting pagination on search', async () => {
  vi.mocked(investmentAreasApi.metros).mockResolvedValue({ ...catalogue,
    metros: Array.from({ length: 61 }, (_, index) => ({ cbsa: String(10000 + index), name: `Metro ${index}`, score: index === 0 ? 0 : null })) });
  setup();
  const list = await screen.findByRole('list', { name: 'Research metros' });
  expect(within(list).getAllByRole('listitem')).toHaveLength(25);
  expect(screen.getByText('Research score: 0 / 1')).toBeVisible();
  expect(screen.getAllByRole('option')).toHaveLength(62);
  fireEvent.click(screen.getByRole('button', { name: 'Next metros' }));
  expect(screen.getByText('Metros 26-50 of 61')).toBeVisible();
  fireEvent.click(screen.getByRole('button', { name: 'Next metros' }));
  expect(screen.getByText('Metros 51-61 of 61')).toBeVisible();
  expect(screen.getByRole('button', { name: 'Next metros' })).toBeDisabled();
  fireEvent.click(screen.getByRole('button', { name: 'Previous metros' }));
  expect(screen.getByText('Metros 26-50 of 61')).toBeVisible();
  fireEvent.change(screen.getByRole('searchbox', { name: 'Search research metros' }), { target: { value: '10060' } });
  expect(screen.getByRole('button', { name: 'Metro 60 (10060)' })).toBeVisible();
  expect(screen.getByText('Metros 1-1 of 1')).toBeVisible();
  fireEvent.change(screen.getByRole('searchbox'), { target: { value: 'no such metro' } });
  expect(screen.getByRole('status')).toHaveTextContent('No research metros match');
});

it('retries catalogue errors safely and hides catalogue rows during refresh', async () => {
  vi.mocked(investmentAreasApi.metros).mockRejectedValueOnce(new Error('private URL'));
  setup();
  expect(await screen.findByRole('alert')).toHaveTextContent('Investment area research could not be loaded');
  expect(screen.queryByText('private URL')).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Retry' }));
  await screen.findByRole('button', { name: 'Ocala (36100)' });
  vi.mocked(investmentAreasApi.metros).mockImplementation(() => new Promise(() => {}));
  fireEvent.click(screen.getByRole('button', { name: 'Refresh investment areas' }));
  await waitFor(() => expect(screen.queryByRole('list', { name: 'Research metros' })).not.toBeInTheDocument());
});

it.each(['loading', 'organization', 'user', 'role'])('does not request research for an unusable %s', condition => {
  if (condition === 'loading') auth.isLoading = true;
  if (condition === 'organization') auth.organizationId = '';
  if (condition === 'user') auth.user.id = '';
  if (condition === 'role') auth.role = 'invalid';
  const get = vi.spyOn(investmentAreasApi, 'get');
  setup();
  expect(get).not.toHaveBeenCalled();
  expect(investmentAreasApi.metros).not.toHaveBeenCalled();
});

it.each(['organization', 'user', 'role', 'session'])('hides research immediately when %s changes', async field => {
  vi.spyOn(investmentAreasApi, 'get').mockResolvedValue(fixture);
  const { rerender, client } = setup();
  await selectMetro();
  await screen.findByText('Investment quality unavailable');
  vi.mocked(investmentAreasApi.metros).mockImplementation(() => new Promise(() => {}));
  if (field === 'organization') auth.organizationId = 'org-b';
  if (field === 'user') auth.user = { id: 'user-b' };
  if (field === 'role') auth.role = 'editor';
  if (field === 'session') auth.isAuthenticated = false;
  rerender(<QueryClientProvider client={client}><InvestmentAreaPanel /></QueryClientProvider>);
  expect(screen.queryByText('Investment quality unavailable')).not.toBeInTheDocument();
  expect(screen.queryByRole('meter')).not.toBeInTheDocument();
});

it('uses the authenticated catalogue endpoint', async () => {
  vi.mocked(investmentAreasApi.metros).mockRestore();
  const get = vi.spyOn(apiClient, 'get').mockResolvedValue(catalogue);
  expect(await investmentAreasApi.metros()).toEqual(catalogue);
  expect(get).toHaveBeenCalledWith('/investment-areas/metros');
});
