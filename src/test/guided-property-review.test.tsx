import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ReviewProperties, SavedShortlist } from '@/pages/PropertyReview';
import { propertyReviewApi, type PropertyReviewList, type PropertyReviewState } from '@/api/propertyReview';
import { propertyEvidenceApi, type PropertyEvidenceView } from '@/api/propertyEvidence';
import type { ResearchProperty } from '@/api/propertyIntake';
const auth = vi.hoisted(() => ({ user: { id: 'guided-user' }, organizationId: 'guided-org', role: 'editor', isDemo: false }));
vi.mock('@/contexts/AuthContext', () => ({ useAuth: () => auth }));
vi.mock('@/components/Layout', () => ({ Layout: ({ children }: { children: React.ReactNode }) => <main>{children}</main> }));
vi.mock('@/api/propertyReview', () => ({ propertyReviewApi: { list: vi.fn(), save: vi.fn() } }));
vi.mock('@/api/propertyEvidence', () => ({ propertyEvidenceApi: { get: vi.fn() } }));
const property: ResearchProperty = { id: 'guided-p1', address: '10 Synthetic Way', city: 'Columbus', state: 'OH', zip_code: null, county: 'Franklin', parcel_id: null, unit_count: null, owner_of_record: null, source_name: 'Synthetic CSV', source_record_id: null, source_reference: null, checked_date: '2026-12-30', evidence_status: 'unreviewed', independently_verified: false, created_at: '2026-12-30T00:00:00Z' };
const state: PropertyReviewState = { status: 'unreviewed', version: 0, note: null, follow_up_date: null, updated_at: null };
function result(status: PropertyReviewState['status'] = 'unreviewed', version = 0): PropertyReviewList { return { items: [{ property, review: { ...state, status, version } }], limit: 50, offset: 0, next_offset: null, has_more: false }; }
const evidence: PropertyEvidenceView = { property, buy_box: { id: 'box', name: 'Ohio apartments', state: 'OH', county: 'Franklin', min_units: 20, max_units: 100, version: 2, created_at: '', updated_at: '' }, recorded_fit: { status: 'unknown', buy_box_id: 'box', buy_box_version: 2, method: 'property-buy-box-v1', checks: [{ criterion: 'unit_count', status: 'unknown', explanation: 'Unit count is missing; fit cannot be confirmed.', actual: null, expected: '20–100' }] }, facts: [{ fact_key: 'unit_count', label: 'Unit count', status: 'missing', values: [], warnings: [] }], claims: [], summary: { missing_fact_keys: ['unit_count'], conflicting_fact_keys: [], unconfirmed_fact_keys: [], recheck_due_claim_ids: [], active_claim_count: 0, withdrawn_claim_count: 0 }, coverage: { development: { status: 'not_connected', explanation: '' }, financing: { status: 'not_connected', explanation: '' } }, read_contract: 'test', recheck_after_days: 30, as_of_date: '2026-12-30', method: 'property-evidence-v1', snapshot_fingerprint: 'synthetic', coverage_complete: false };
function mount(view: 'review' | 'shortlist' = 'review') { return render(view === 'review' ? <ReviewProperties /> : <SavedShortlist />, { wrapper: ({ children }) => <MemoryRouter><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{children}</QueryClientProvider></MemoryRouter> }); }
function expandFacts() { const details = screen.getByText('Fit and missing facts').closest('details')!; details.open = true; fireEvent(details, new Event('toggle')); }
beforeEach(() => { vi.resetAllMocks(); auth.user.id = 'guided-user'; auth.organizationId = 'guided-org'; auth.role = 'editor'; auth.isDemo = false; vi.mocked(propertyReviewApi.list).mockResolvedValue(result()); vi.mocked(propertyReviewApi.save).mockImplementation(async (_id, body) => ({ review: { ...state, status: body.status, version: body.expected_version + 1, note: body.note, follow_up_date: body.follow_up_date } })); vi.mocked(propertyEvidenceApi.get).mockResolvedValue(evidence); });
afterEach(() => { cleanup(); vi.restoreAllMocks(); });
describe('Guided property destinations', () => {
  it('starts Review Properties on the server unreviewed filter and keeps import/criteria next steps clear', async () => {
    mount(); expect(screen.getByRole('heading', { name: 'Review properties', level: 1 })).toBeInTheDocument();
    await screen.findByRole('article'); expect(propertyReviewApi.list).toHaveBeenCalledWith('unreviewed', 0);
    expect(screen.getByRole('link', { name: 'Import property CSV' })).toHaveAttribute('href', '/property-intake');
    expect(screen.getByRole('link', { name: 'Buying criteria' })).toHaveAttribute('href', '/property-buy-box');
    expect(screen.getByRole('link', { name: 'Saved shortlist' })).toHaveAttribute('href', '/shortlist');
    expect(propertyEvidenceApi.get).not.toHaveBeenCalled();
  });
  it('uses server saved/follow-up filters rather than filtering only the current client page', async () => {
    vi.mocked(propertyReviewApi.list).mockImplementation(async (filter, offset) => ({ ...result(filter === 'follow_up' ? 'follow_up' : 'saved', 1), offset: offset ?? 0, has_more: !offset, next_offset: offset ? null : 50 }));
    mount('shortlist'); await screen.findByText('Review status: Saved'); expect(propertyReviewApi.list).toHaveBeenCalledWith('saved', 0);
    fireEvent.click(screen.getByRole('button', { name: 'Next reviews' })); await screen.findByText('Showing 51–51 properties.'); expect(propertyReviewApi.list).toHaveBeenLastCalledWith('saved', 50);
    fireEvent.change(screen.getByLabelText('Review status filter'), { target: { value: 'follow_up' } }); await screen.findByText('Review status: Follow-up'); expect(propertyReviewApi.list).toHaveBeenLastCalledWith('follow_up', 0);
    expect(screen.queryByRole('option', { name: 'All properties' })).not.toBeInTheDocument();
  });
  it('removes a dismissed saved card, explains the changed page and refreshes without silently moving other drafts', async () => {
    vi.mocked(propertyReviewApi.list).mockResolvedValueOnce(result('saved', 3)).mockResolvedValue({ ...result('saved', 1), items: [{ property: { ...property, id: 'p2', address: '20 Synthetic Way' }, review: { ...state, status: 'saved', version: 1 } }] });
    mount('shortlist'); await screen.findByText('Review status: Saved'); fireEvent.click(screen.getByRole('button', { name: 'Dismiss property' }));
    await screen.findByText('Refresh this page to continue'); expect(screen.queryByRole('article')).not.toBeInTheDocument(); expect(propertyReviewApi.list).toHaveBeenCalledTimes(1);
    expect(propertyReviewApi.save).toHaveBeenCalledWith('guided-p1', { status: 'dismissed', expected_version: 3, note: null, follow_up_date: null });
    expect(screen.getByText(/Shortlist updated. Other drafts are preserved/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Refresh queue (discard drafts)' })); await screen.findByRole('article', { name: '20 Synthetic Way' }); expect(propertyReviewApi.list).toHaveBeenCalledTimes(2);
  });
  it('returns a saved property to review through the versioned API without deleting it', async () => {
    vi.mocked(propertyReviewApi.list).mockResolvedValue(result('saved', 2)); mount('shortlist'); await screen.findByText('Review status: Saved');
    fireEvent.click(screen.getByRole('button', { name: 'Return to review' })); await screen.findByText('Refresh this page to continue');
    expect(propertyReviewApi.save).toHaveBeenCalledWith('guided-p1', expect.objectContaining({ status: 'unreviewed', expected_version: 2 }));
  });
  it('shows an honest shortlist empty state with a route back to review', async () => {
    vi.mocked(propertyReviewApi.list).mockResolvedValue({ ...result(), items: [] }); mount('shortlist'); await screen.findByText('No saved properties on this page');
    expect(screen.getAllByRole('link', { name: 'Review properties' }).every(link => link.getAttribute('href') === '/review-properties')).toBe(true);
  });
  it('loads exact-property recorded fit on demand, exposing unknowns and missing facts without inventing a score', async () => {
    mount(); await screen.findByRole('article'); expandFacts(); await screen.findByText('Fit unknown');
    expect(propertyEvidenceApi.get).toHaveBeenCalledWith('guided-p1'); expect(screen.getByText('Missing facts: Unit count')).toBeInTheDocument();
    expect(screen.getByText('Unit count is missing; fit cannot be confirmed.')).toBeInTheDocument(); expect(screen.getByText(/criteria version 2/)).toBeInTheDocument();
    expect(screen.getByText(/not an investment recommendation/)).toBeInTheDocument();
  });
  it('does not display a fabricated fit when the facts request fails and retries only explicitly', async () => {
    vi.mocked(propertyEvidenceApi.get).mockRejectedValueOnce(new Error('Offline')); mount(); await screen.findByRole('article'); expandFacts();
    await screen.findByText('Could not load fit and facts. No assessment is shown.'); expect(screen.queryByText('Fit unknown')).not.toBeInTheDocument(); expect(propertyEvidenceApi.get).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByRole('button', { name: 'Retry fit and facts' })); await screen.findByText('Fit unknown'); expect(propertyEvidenceApi.get).toHaveBeenCalledTimes(2);
  });
  it('keeps viewer access read-only, including shortlist cards', async () => {
    auth.role = 'viewer'; vi.mocked(propertyReviewApi.list).mockResolvedValue(result('saved', 1)); mount('shortlist'); await screen.findByText('Review status: Saved');
    expect(screen.queryByRole('button', { name: 'Save property' })).not.toBeInTheDocument(); expect(screen.queryByRole('button', { name: 'Dismiss property' })).not.toBeInTheDocument(); expect(propertyReviewApi.save).not.toHaveBeenCalled();
    expect(screen.queryByRole('link', { name: 'Import property CSV' })).not.toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'View imported properties' })).toHaveAttribute('href', '/property-intake');
    expect(screen.getByRole('link', { name: 'View buying criteria' })).toHaveAttribute('href', '/property-buy-box');
  });
  it('does not claim the workspace is empty when its unreviewed page is empty', async () => {
    vi.mocked(propertyReviewApi.list).mockImplementation(async filter => filter === 'unreviewed' ? { ...result(), items: [] } : result('saved', 1));
    mount(); await screen.findByText('No properties in this view');
    expect(screen.getByRole('link', { name: 'Open saved shortlist' })).toHaveAttribute('href', '/shortlist');
    expect(screen.getByText(/Saved and follow-up properties can still be available in your shortlist/)).toBeInTheDocument();
    expect(screen.queryByText(/workspace is empty|No properties yet|All properties reviewed/i)).not.toBeInTheDocument();
    expect(propertyReviewApi.list).toHaveBeenCalledTimes(1); expect(propertyReviewApi.list).toHaveBeenLastCalledWith('unreviewed', 0);
  });
  it('uses read-only nouns rather than writable import CTAs in an empty viewer review', async () => {
    auth.role = 'viewer'; vi.mocked(propertyReviewApi.list).mockResolvedValue({ ...result(), items: [] });
    mount(); await screen.findByText('No properties in this view');
    expect(screen.getAllByRole('link', { name: 'View imported properties' }).every(link => link.getAttribute('href') === '/property-intake')).toBe(true);
    expect(screen.getByRole('link', { name: 'Open saved shortlist' })).toHaveAttribute('href', '/shortlist');
    expect(screen.queryByRole('link', { name: /Import (a property CSV|property CSV)/ })).not.toBeInTheDocument();
    expect(screen.getByText(/An editor can change review decisions/)).toBeInTheDocument();
    expect(propertyReviewApi.save).not.toHaveBeenCalled();
  });
  it('never loads private lists or facts in demo mode', () => {
    auth.isDemo = true; mount('shortlist'); expect(screen.getByText(/Sign in to a private workspace/)).toBeInTheDocument(); expect(propertyReviewApi.list).not.toHaveBeenCalled(); expect(propertyEvidenceApi.get).not.toHaveBeenCalled();
  });
  it('does not surface an old workspace facts response after switching workspace', async () => {
    let resolve!: (value: PropertyEvidenceView) => void; vi.mocked(propertyEvidenceApi.get).mockReturnValueOnce(new Promise(done => { resolve = done; }));
    const view = mount(); await screen.findByRole('article'); expandFacts(); await waitFor(() => expect(propertyEvidenceApi.get).toHaveBeenCalledTimes(1));
    auth.organizationId = 'another-workspace'; view.rerender(<ReviewProperties />); await screen.findByRole('article');
    await act(async () => resolve({ ...evidence, recorded_fit: { ...evidence.recorded_fit, status: 'fit' }, buy_box: { ...evidence.buy_box!, name: 'PRIVATE OLD CRITERIA' } }));
    expect(screen.queryByText(/PRIVATE OLD CRITERIA/)).not.toBeInTheDocument(); expect(screen.queryByText('Fits stated criteria')).not.toBeInTheDocument();
  });
});
