import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { apiClient } from '@/api/client';
import { permitActivityScoresApi, type PermitActivityScoreResponse } from '@/api/permitActivityScores';
import { PermitActivityScores } from '@/components/PermitActivityScores';

const auth = vi.hoisted(() => ({ organizationId: 'org-a', user: { id: 'user-a' }, role: 'viewer', isAuthenticated: true, isLoading: false }));
vi.mock('@/contexts/AuthContext', () => ({ useAuth: () => auth }));
vi.mock('@/api/client', () => ({ apiClient: { get: vi.fn() } }));

function report(overrides: Partial<PermitActivityScoreResponse> = {}): PermitActivityScoreResponse {
  return {
    model_version: 'permit-recency-v1', measured_at: '2026-12-07T12:00:00Z',
    window_start: '2026-06-10T12:00:00Z', window_days: 180, state: null,
    limit: 25, offset: 0, next_offset: null, previous_offset: null,
    items: [{ state: 'FL', jurisdiction: 'Ocala', total: 14, dated: 10, recent: 3, undated: 2, future_dated: 2, score: 30, status: 'available' }],
    ...overrides,
  };
}

function mount(query = new QueryClient({ defaultOptions: { queries: { retry: false } } })) {
  const tree = () => <QueryClientProvider client={query}><PermitActivityScores /></QueryClientProvider>;
  const view = render(tree());
  return { ...view, query, update: () => view.rerender(tree()) };
}

beforeEach(() => {
  vi.resetAllMocks();
  Object.assign(auth, { organizationId: 'org-a', user: { id: 'user-a' }, role: 'viewer', isAuthenticated: true, isLoading: false });
  vi.mocked(apiClient.get).mockResolvedValue(report());
  Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText: vi.fn().mockResolvedValue(undefined) } });
});
afterEach(cleanup);

describe('permit recency panel', () => {
  it('uses the actual API contract and exact counts without an investment proxy', async () => {
    const { query } = mount();
    const row = await screen.findByRole('listitem');
    expect(within(row).getByText('30 / 100')).toBeVisible();
    expect(within(row).getByText('3 recent / 10 dated')).toBeVisible();
    expect(row).toHaveTextContent('14 total');
    expect(row).toHaveTextContent('2 undated');
    expect(row).toHaveTextContent('2 future-dated');
    expect(screen.getByRole('heading', { name: 'Permit activity' })).toBeVisible();
    expect(screen.getByText(/not investment quality/i)).toBeVisible();
    expect(apiClient.get).toHaveBeenCalledWith('/permit-activity-scores', { state: undefined, limit: 25, offset: 0 });
    expect(query.getQueryCache().getAll()[0].queryKey).toEqual(['permit-activity-scores', 'org-a', 'user-a', 'viewer', '', 0]);
    expect(screen.getByRole('option', { name: 'Florida (FL)' })).toBeVisible();
    expect(screen.getByRole('option', { name: 'District of Columbia (DC)' })).toBeVisible();
    expect(screen.getAllByRole('option')).toHaveLength(53);
  });

  it('keeps genuine zero, missing dates, and unknown geography distinct', async () => {
    const item = report().items[0];
    vi.mocked(apiClient.get).mockResolvedValue(report({ items: [
      { ...item, jurisdiction: 'Zero area', score: 0, recent: 0 },
      { ...item, jurisdiction: 'No dates', score: null, dated: 0, recent: 0, total: 14, undated: 14, future_dated: 0, status: 'missing_dates' },
      { ...item, state: '__unknown__', jurisdiction: '__unknown__', score: null, status: 'unknown_geography' },
    ] }));
    mount();
    await screen.findByText('Zero area');
    const rows = screen.getAllByRole('listitem');
    expect(rows[0]).toHaveTextContent('0 / 100');
    expect(rows[1]).toHaveTextContent('Unavailable: missing filing dates');
    expect(rows[2]).toHaveTextContent('Unavailable: unknown geography');
    expect(rows[2]).toHaveTextContent('Unknown state');
    expect(rows[2]).toHaveTextContent('Unknown jurisdiction');
    expect(rows[1]).not.toHaveTextContent('/ 100');
    expect(rows[2]).not.toHaveTextContent('/ 100');
  });

  it('follows server pagination and resets to page one on state changes without stale rows', async () => {
    vi.mocked(apiClient.get).mockImplementation(async (_path, params) => report({
      offset: Number(params?.offset), next_offset: Number(params?.offset) + 25,
      previous_offset: Number(params?.offset) === 0 ? null : Number(params?.offset) - 25,
      items: [{ ...report().items[0], jurisdiction: `Area ${params?.offset}` }],
    }));
    mount();
    await screen.findByText('Area 0');
    expect(screen.getByRole('button', { name: 'Previous jurisdictions' })).toBeDisabled();
    for (const offset of [25, 50, 75, 100]) {
      fireEvent.click(screen.getByRole('button', { name: 'Next jurisdictions' }));
      await screen.findByText(`Area ${offset}`);
    }
    fireEvent.click(screen.getByRole('button', { name: 'Previous jurisdictions' }));
    await screen.findByText('Area 75');
    vi.mocked(apiClient.get).mockImplementation(() => new Promise(() => {}));
    fireEvent.change(screen.getByRole('combobox', { name: 'State' }), { target: { value: 'NC' } });
    expect(screen.queryByText('Area 75')).not.toBeInTheDocument();
    await waitFor(() => expect(apiClient.get).toHaveBeenLastCalledWith('/permit-activity-scores', { state: 'NC', limit: 25, offset: 0 }));
  });

  it('labels a rounded tiny percentage separately from no recent filings', async () => {
    vi.mocked(apiClient.get).mockResolvedValue(report({ items: [{ ...report().items[0],
      total: 2500, dated: 2500, recent: 1, undated: 0, future_dated: 0, score: 0 }] }));
    mount();
    expect(await screen.findByText('<0.1 / 100')).toBeVisible();
    expect(screen.getByText('1 recent / 2,500 dated')).toBeVisible();
    fireEvent.click(screen.getByRole('button', { name: /Copy permit recency summary/ }));
    await waitFor(() => expect(navigator.clipboard.writeText).toHaveBeenCalledWith(
      expect.stringContaining('Permit recency score: <0.1 / 100.')));
  });

  it('supports unknown-state and all-state filters', async () => {
    mount(); await screen.findByText('Ocala');
    expect(navigator.clipboard.writeText).not.toHaveBeenCalled();
    fireEvent.change(screen.getByRole('combobox', { name: 'State' }), { target: { value: '__unknown__' } });
    await waitFor(() => expect(apiClient.get).toHaveBeenLastCalledWith('/permit-activity-scores', { state: '__unknown__', limit: 25, offset: 0 }));
    fireEvent.change(screen.getByRole('combobox', { name: 'State' }), { target: { value: '' } });
    await waitFor(() => expect(apiClient.get).toHaveBeenLastCalledWith('/permit-activity-scores', { state: undefined, limit: 25, offset: 0 }));
  });

  it.each(['organizationId', 'user', 'role'] as const)('resets pagination and hides late or cached rows when %s changes', async field => {
    vi.mocked(apiClient.get).mockResolvedValue(report({ next_offset: 25 }));
    const view = mount(); await screen.findByText('Ocala');
    fireEvent.click(screen.getByRole('button', { name: 'Next jurisdictions' }));
    await waitFor(() => expect(apiClient.get).toHaveBeenCalledTimes(2));
    let resolve!: (data: PermitActivityScoreResponse) => void;
    vi.mocked(apiClient.get).mockImplementationOnce(() => new Promise(done => { resolve = done; }));
    if (field === 'user') auth.user = { id: 'user-b' };
    else auth[field] = field === 'role' ? 'editor' : 'org-b';
    view.update();
    expect(screen.queryByText('Ocala')).not.toBeInTheDocument();
    await waitFor(() => expect(apiClient.get).toHaveBeenLastCalledWith('/permit-activity-scores', { state: undefined, limit: 25, offset: 0 }));
    auth.isAuthenticated = false; view.update();
    await act(async () => resolve(report({ items: [{ ...report().items[0], jurisdiction: 'Late private area' }] })));
    expect(screen.queryByText('Late private area')).not.toBeInTheDocument();
    expect(screen.queryByText('Ocala')).not.toBeInTheDocument();
  });

  it.each(['loading', 'anonymous', 'missing-org', 'missing-user', 'invalid-role'])('makes no request for an unusable session: %s', condition => {
    if (condition === 'loading') auth.isLoading = true;
    if (condition === 'anonymous') auth.isAuthenticated = false;
    if (condition === 'missing-org') auth.organizationId = '';
    if (condition === 'missing-user') auth.user = { id: '' };
    if (condition === 'invalid-role') auth.role = 'unexpected';
    mount();
    expect(apiClient.get).not.toHaveBeenCalled();
    expect(screen.getByRole('status')).toHaveTextContent(condition === 'loading' ? 'Loading session' : 'Sign in');
  });

  it('shows loading, safe error, explicit retry, and empty states', async () => {
    vi.mocked(apiClient.get).mockRejectedValueOnce(new Error('private provider URL'));
    mount();
    expect(screen.getByRole('status')).toHaveTextContent('Loading permit activity');
    expect(await screen.findByRole('alert')).toHaveTextContent('Permit activity scores could not be loaded.');
    expect(screen.queryByText('private provider URL')).not.toBeInTheDocument();
    vi.mocked(apiClient.get).mockResolvedValue(report({ items: [] }));
    fireEvent.click(screen.getByRole('button', { name: 'Retry permit activity scores' }));
    expect(await screen.findByText('No stored permit records for this selection.')).toBeVisible();
  });

  it('copies an exact public-record summary with dates, counts, score and limitations only', async () => {
    mount(); await screen.findByText('Ocala');
    fireEvent.click(screen.getByRole('button', { name: 'Copy permit recency summary for Ocala, FL' }));
    await waitFor(() => expect(navigator.clipboard.writeText).toHaveBeenCalledWith([
      'Ocala, FL', 'Measured at: 2026-12-07T12:00:00Z (query time, not publisher freshness).',
      'Filing window: 2026-06-10T12:00:00Z to 2026-12-07T12:00:00Z (180 days, inclusive).',
      'Records: 14 total; 3 recent; 10 dated; 2 undated; 2 future-dated.',
      'Permit recency score: 30 / 100.',
      'Public records only. Retained workspace inventory, not a complete city inventory or peer ranking. Filings may include licenses or alterations; not unique projects or openings. Not investment quality, appreciation, market momentum or expected returns. Capture windows and source mix can change this score without market change. Undated and future-dated filings are excluded from the denominator. Missing dates or geography mean unavailable, not zero.',
    ].join('\n')));
    expect(await screen.findByRole('status')).toHaveTextContent('Summary copied.');
  });

  it('copies null as unavailable rather than a zero score', async () => {
    vi.mocked(apiClient.get).mockResolvedValue(report({ items: [{ ...report().items[0], score: null, status: 'unknown_geography', state: '__unknown__', jurisdiction: '__unknown__' }] }));
    mount(); await screen.findByText('Unknown jurisdiction');
    fireEvent.click(screen.getByRole('button', { name: 'Copy permit recency summary for Unknown jurisdiction, Unknown state' }));
    await waitFor(() => expect(navigator.clipboard.writeText).toHaveBeenCalledWith(expect.stringContaining('Permit recency score: Unavailable: unknown geography.')));
  });

  it.each(['denied', 'missing'])('announces clipboard %s without claiming success', async condition => {
    if (condition === 'missing') Object.defineProperty(navigator, 'clipboard', { configurable: true, value: undefined });
    else vi.mocked(navigator.clipboard.writeText).mockRejectedValue(new Error('denied'));
    mount(); await screen.findByText('Ocala');
    fireEvent.click(screen.getByRole('button', { name: 'Copy permit recency summary for Ocala, FL' }));
    expect(await screen.findByRole('status')).toHaveTextContent('Clipboard unavailable. Summary was not copied.');
  });

  it('hides previous rows and copy outcomes during a refetch and after its failure', async () => {
    mount(); await screen.findByText('Ocala');
    fireEvent.click(screen.getByRole('button', { name: 'Copy permit recency summary for Ocala, FL' }));
    await screen.findByText('Summary copied.');
    let reject!: (error: Error) => void;
    vi.mocked(apiClient.get).mockImplementationOnce(() => new Promise((_resolve, fail) => { reject = fail; }));
    fireEvent.click(screen.getByRole('button', { name: 'Refresh permit activity scores' }));
    await waitFor(() => expect(screen.queryByText('Ocala')).not.toBeInTheDocument());
    expect(screen.queryByText('Summary copied.')).not.toBeInTheDocument();
    await act(async () => reject(new Error('failed')));
    await screen.findByRole('alert');
    expect(screen.queryByText('Ocala')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Copy permit recency/ })).not.toBeInTheDocument();
  });

  it.each(['state', 'offset', 'organizationId', 'user', 'role'])('discards pending clipboard outcomes when %s changes', async field => {
    vi.mocked(apiClient.get).mockResolvedValue(report({ next_offset: 25 }));
    let finishCopy!: () => void;
    vi.mocked(navigator.clipboard.writeText).mockImplementationOnce(() => new Promise(resolve => { finishCopy = resolve; }));
    const view = mount(); await screen.findByText('Ocala');
    fireEvent.click(screen.getByRole('button', { name: 'Copy permit recency summary for Ocala, FL' }));
    vi.mocked(apiClient.get).mockImplementation(() => new Promise(() => {}));
    if (field === 'state') fireEvent.change(screen.getByRole('combobox', { name: 'State' }), { target: { value: 'FL' } });
    else if (field === 'offset') fireEvent.click(screen.getByRole('button', { name: 'Next jurisdictions' }));
    else {
      if (field === 'user') auth.user = { id: 'user-b' };
      else if (field === 'role') auth.role = 'editor';
      else auth.organizationId = 'org-b';
      view.update();
    }
    await waitFor(() => expect(screen.queryByText('Ocala')).not.toBeInTheDocument());
    await act(async () => finishCopy());
    expect(screen.queryByText('Summary copied.')).not.toBeInTheDocument();
    expect(screen.queryByText('Clipboard unavailable. Summary was not copied.')).not.toBeInTheDocument();
    expect(navigator.clipboard.writeText).toHaveBeenCalledTimes(1);
  });

  it('shows every jurisdiction in a full 25-row response and preserves server score precision', async () => {
    vi.mocked(apiClient.get).mockResolvedValue(report({ items: Array.from({ length: 25 }, (_, index) => ({
      ...report().items[0], jurisdiction: `Jurisdiction ${index + 1}`, score: 33.3, recent: 1, dated: 3,
    })) }));
    mount(); await screen.findByText('Jurisdiction 25');
    expect(screen.getAllByRole('listitem')).toHaveLength(25);
    expect(screen.getAllByText('33.3 / 100')).toHaveLength(25);
    expect(screen.getByText('Jurisdictions 1-25')).toBeVisible();
    expect(screen.getByRole('button', { name: 'Next jurisdictions' })).toBeDisabled();
  });
});

describe('permit recency client', () => {
  it('forwards optional state with a fixed panel-sized page', async () => {
    await permitActivityScoresApi.get({ state: 'FL', offset: 25 });
    expect(apiClient.get).toHaveBeenCalledWith('/permit-activity-scores', { state: 'FL', offset: 25, limit: 25 });
  });
});
