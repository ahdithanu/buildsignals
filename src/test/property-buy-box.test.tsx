import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import PropertyBuyBox from '@/pages/PropertyBuyBox';
import { ApiError } from '@/api/client';
import { propertyBuyBoxApi, type PropertyBuyBox as SavedBox, type PropertyFitList } from '@/api/propertyBuyBox';
import type { ResearchProperty } from '@/api/propertyIntake';

const auth = vi.hoisted(() => ({ user: { id: 'user-1' }, organizationId: 'org-1', role: 'editor', isDemo: false }));
vi.mock('@/contexts/AuthContext', () => ({ useAuth: () => auth }));
vi.mock('@/components/Layout', () => ({ Layout: ({ children }: { children: React.ReactNode }) => <main>{children}</main> }));
vi.mock('@/api/propertyBuyBox', () => ({ propertyBuyBoxApi: { get: vi.fn(), save: vi.fn(), properties: vi.fn(), export: vi.fn() } }));
const box: SavedBox = { id: 'box-1', name: 'Ohio pilot', state: 'OH', county: 'Franklin', min_units: 20, max_units: 100, version: 1, created_at: '2026-01-01', updated_at: '2026-01-01' };
const property = { id: 'p1', address: '100 Synthetic Street', city: 'Columbus', state: 'OH', zip_code: null, county: null, parcel_id: null, unit_count: null, owner_of_record: null, source_name: null, source_record_id: null, source_reference: 'javascript:alert(1)', checked_date: null, evidence_status: 'unreviewed', independently_verified: false, created_at: '2026-01-01' } satisfies ResearchProperty;
function data(saved: SavedBox | null = box): PropertyFitList {
  return { buy_box: saved, has_more: false, limit: 100, offset: 0, next_offset: null, items: [{ property, fit: { status: saved ? 'unknown' : 'not_configured', method: 'property-buy-box-v1', buy_box_id: saved?.id ?? null, buy_box_version: saved?.version ?? null, checks: saved ? [
    { criterion: 'state', status: 'match', actual: 'OH', expected: 'OH', explanation: 'Recorded state OH matches OH.' },
    { criterion: 'county', status: 'unknown', actual: null, expected: 'Franklin', explanation: 'County is missing; Franklin cannot be confirmed.' },
    { criterion: 'unit_count', status: 'unknown', actual: null, expected: '20–100', explanation: 'Unit count is missing; 20–100 cannot be confirmed.' },
  ] : [] } }] };
}
function mount() {
  return render(<PropertyBuyBox />, { wrapper: ({ children }) => <MemoryRouter><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{children}</QueryClientProvider></MemoryRouter> });
}
const input = (label: string) => screen.getByLabelText(label, { exact: true });
async function ready() { await screen.findByText('Ohio pilot · version 1'); }

describe('Saved property buy box', () => {
  beforeEach(() => {
    vi.resetAllMocks(); auth.organizationId = 'org-1'; auth.role = 'editor'; auth.isDemo = false;
    vi.mocked(propertyBuyBoxApi.properties).mockResolvedValue(data());
    vi.mocked(propertyBuyBoxApi.get).mockResolvedValue({ buy_box: box });
    vi.mocked(propertyBuyBoxApi.save).mockResolvedValue({ buy_box: { ...box, version: 2 } });
  });
  afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

  it('shows saved criteria separately from an unsaved draft and preserves unknown explanations', async () => {
    mount(); await ready();
    expect(input('Minimum units')).toHaveValue(20);
    const applied = screen.getByRole('region', { name: 'Applied saved buy box' });
    expect(within(applied).getByText(/Units 20–100/)).toBeInTheDocument();
    fireEvent.change(input('Minimum units'), { target: { value: '50' } });
    expect(screen.getByText('Unsaved draft. Results use the saved criteria below.')).toBeInTheDocument();
    expect(within(applied).getByText(/Units 20–100/)).toBeInTheDocument();
    expect(propertyBuyBoxApi.save).not.toHaveBeenCalled();
    const card = screen.getByRole('article', { name: property.address });
    expect(within(card).getByText('Unknown', { exact: true })).toBeInTheDocument();
    expect(within(card).getByText(/County is missing/)).toBeInTheDocument();
    expect(within(card).getByText(/Unit count is missing/)).toBeInTheDocument();
    expect(within(card).getByText(/Units: Unknown/)).toBeInTheDocument();
    expect(within(card).queryByText('Fits stated criteria')).not.toBeInTheDocument();
    expect(within(card).getByText(/javascript:alert\(1\)/)).toBeInTheDocument();
    expect(within(card).queryByRole('link', { name: /javascript:alert/ })).not.toBeInTheDocument();
    expect(within(card).getByRole('link', { name: 'View evidence' })).toHaveAttribute('href', '/property-evidence/p1');
  });


  it('shows a known zero and an exclusion alongside unknown facts without inventing a fit', async () => {
    const excluded = data();
    excluded.items[0].property = { ...property, unit_count: 0 };
    excluded.items[0].fit.status = 'excluded';
    excluded.items[0].fit.checks[2] = { criterion: 'unit_count', status: 'excluded', actual: 0, expected: '20–100', explanation: 'Recorded units 0 are below minimum 20.' };
    vi.mocked(propertyBuyBoxApi.properties).mockResolvedValueOnce(excluded);
    mount(); await ready(); const card = screen.getByRole('article');
    expect(within(card).getByText(/Units: 0/)).toBeInTheDocument();
    expect(within(card).getByText('Excluded', { exact: true })).toBeInTheDocument();
    expect(within(card).getByText(/County is missing/)).toBeInTheDocument();
    expect(within(card).getByText(/Recorded units 0 are below minimum 20/)).toBeInTheDocument();
    expect(within(card).queryByText('Fits stated criteria')).not.toBeInTheDocument();
  });

  it('hides previously loaded fit cards after a failed refresh and preserves the draft', async () => {
    vi.mocked(propertyBuyBoxApi.properties).mockResolvedValueOnce(data()).mockRejectedValueOnce(new Error('offline'));
    mount(); await ready(); expect(screen.getByRole('article')).toBeInTheDocument();
    fireEvent.change(input('Minimum units'), { target: { value: '45' } });
    fireEvent.click(screen.getByRole('button', { name: 'Refresh fit results' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Could not load saved criteria');
    expect(screen.queryByRole('article')).not.toBeInTheDocument();
    expect(input('Minimum units')).toHaveValue(45);
    expect(screen.getByRole('button', { name: 'Export fit results CSV' })).toBeDisabled();
  });

  it('saves explicit null bounds and preserves zero as a real configured bound', async () => {
    vi.mocked(propertyBuyBoxApi.properties).mockResolvedValueOnce(data(null)).mockResolvedValue(data({ ...box, state: null, county: null, min_units: 0, max_units: null }));
    vi.mocked(propertyBuyBoxApi.save).mockResolvedValue({ buy_box: { ...box, state: null, county: null, min_units: 0, max_units: null } });
    mount(); await screen.findByText(/No saved buy box\. Properties remain/);
    fireEvent.change(input('Buy box name'), { target: { value: 'Zero known' } });
    fireEvent.change(input('Minimum units'), { target: { value: '0' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save buy box' }));
    await screen.findByText('Saved buy box version 1.');
    expect(propertyBuyBoxApi.save).toHaveBeenCalledWith({ name: 'Zero known', state: null, county: null, min_units: 0, max_units: null, expected_version: 0 });
  });

  it('never activates the Ohio suggestion until explicitly saved', async () => {
    vi.mocked(propertyBuyBoxApi.properties).mockResolvedValue(data(null));
    mount(); await screen.findByText(/No saved buy box\. Properties remain/);
    expect(input('State')).toHaveValue('');
    fireEvent.click(screen.getByRole('button', { name: 'Use Ohio pilot preset' }));
    expect(input('State')).toHaveValue('OH'); expect(input('County')).toHaveValue('Franklin');
    expect(input('Minimum units')).toHaveValue(20); expect(input('Maximum units')).toHaveValue(100);
    expect(propertyBuyBoxApi.save).not.toHaveBeenCalled();
    expect(screen.getByText(/No saved buy box\. Properties remain/)).toBeInTheDocument();
    expect(within(screen.getByRole('article')).getByText('No buy box saved')).toBeInTheDocument();
  });

  it('preserves a stale draft until the explicit reload replaces it with the latest version', async () => {
    vi.mocked(propertyBuyBoxApi.save).mockRejectedValueOnce(new ApiError('Stale version', 409));
    const latest = { ...box, name: 'Another editor', version: 3, min_units: 30 };
    vi.mocked(propertyBuyBoxApi.get).mockResolvedValueOnce({ buy_box: latest });
    mount(); await ready(); fireEvent.change(input('Minimum units'), { target: { value: '44' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save buy box' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Your draft is preserved');
    expect(input('Minimum units')).toHaveValue(44);
    expect(screen.getByRole('button', { name: 'Save buy box' })).toBeDisabled();
    vi.mocked(propertyBuyBoxApi.properties).mockResolvedValue(data(latest));
    fireEvent.click(screen.getByRole('button', { name: 'Reload saved buy box' }));
    await screen.findByText(/Reloaded saved criteria/);
    expect(input('Minimum units')).toHaveValue(30); expect(input('Buy box name')).toHaveValue('Another editor');
    vi.mocked(propertyBuyBoxApi.save).mockResolvedValueOnce({ buy_box: { ...latest, version: 4 } });
    fireEvent.click(screen.getByRole('button', { name: 'Save buy box' }));
    await waitFor(() => expect(propertyBuyBoxApi.save).toHaveBeenLastCalledWith(expect.objectContaining({ expected_version: 3, min_units: 30 })));
  });

  it('preserves a rejected draft and requires a genuine criterion', async () => {
    vi.mocked(propertyBuyBoxApi.properties).mockResolvedValue(data(null));
    mount(); await screen.findByText(/No saved buy box\. Properties remain/);
    fireEvent.change(input('Buy box name'), { target: { value: 'No criteria' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save buy box' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Choose at least one');
    expect(propertyBuyBoxApi.save).not.toHaveBeenCalled();
    fireEvent.change(input('State'), { target: { value: 'XY' } });
    vi.mocked(propertyBuyBoxApi.save).mockRejectedValueOnce(new ApiError('State is not supported', 422));
    fireEvent.click(screen.getByRole('button', { name: 'Save buy box' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('State is not supported');
    expect(input('State')).toHaveValue('XY'); expect(input('Buy box name')).toHaveValue('No criteria');
  });

  it('keeps viewers read-only while displaying the saved criteria', async () => {
    auth.role = 'viewer'; mount(); await ready();
    expect(input('Minimum units')).toBeDisabled(); expect(screen.getByRole('button', { name: 'Save buy box' })).toBeDisabled();
    expect(screen.getByText(/You have read-only access/)).toBeInTheDocument();
    expect(propertyBuyBoxApi.save).not.toHaveBeenCalled();
  });

  it('does not fetch or show buy box controls in the public demo', () => {
    auth.isDemo = true; mount();
    expect(propertyBuyBoxApi.properties).not.toHaveBeenCalled();
    expect(screen.queryByLabelText('Minimum units')).not.toBeInTheDocument();
  });

  it('discards a pending save after the workspace changes', async () => {
    let resolve!: (value: { buy_box: SavedBox | null }) => void;
    vi.mocked(propertyBuyBoxApi.save).mockReturnValueOnce(new Promise(done => { resolve = done; }));
    const view = mount(); await ready(); fireEvent.click(screen.getByRole('button', { name: 'Save buy box' }));
    auth.organizationId = 'org-2'; vi.mocked(propertyBuyBoxApi.properties).mockResolvedValue(data(null));
    view.rerender(<PropertyBuyBox />);
    await act(async () => { resolve({ buy_box: { ...box, name: 'Old scope response', version: 8 } }); });
    expect(screen.queryByText(/Saved buy box version 8/)).not.toBeInTheDocument();
    expect(input('Buy box name')).not.toHaveValue('Old scope response');
  });

  it('shows fetch failure without presenting all properties as fitting', async () => {
    vi.mocked(propertyBuyBoxApi.properties).mockRejectedValueOnce(new Error('offline'));
    mount(); expect(await screen.findByRole('alert')).toHaveTextContent('Could not load saved criteria');
    expect(screen.getByRole('button', { name: 'Save buy box' })).toBeDisabled();
    expect(screen.queryByText('Fits stated criteria')).not.toBeInTheDocument();
  });

  it('exports the displayed page against its saved version and preserves sources and omissions', async () => {
    vi.mocked(propertyBuyBoxApi.properties).mockResolvedValueOnce({ ...data(), has_more: true, next_offset: 100 }).mockResolvedValueOnce({ ...data(), offset: 100 });
    vi.mocked(propertyBuyBoxApi.export).mockResolvedValue({ blob: new Blob(['csv']), filename: 'fit.csv', exportedCount: 1, omittedCount: 100 });
    const BaseURL = URL;
    vi.stubGlobal('URL', class extends BaseURL { static createObjectURL = vi.fn(() => 'blob:synthetic'); static revokeObjectURL = vi.fn(); });
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined);
    mount(); await ready(); fireEvent.click(screen.getByRole('button', { name: 'Next properties' }));
    await screen.findByText('Showing 101–101 properties.');
    expect(propertyBuyBoxApi.properties).toHaveBeenCalledWith(100);
    fireEvent.click(screen.getByRole('button', { name: 'Export fit results CSV' }));
    expect(await screen.findByText(/Exported current page: 1 properties\. 100 properties outside/)).toBeInTheDocument();
    expect(propertyBuyBoxApi.export).toHaveBeenCalledWith(100, 1); expect(click).toHaveBeenCalledOnce();
  });
});
