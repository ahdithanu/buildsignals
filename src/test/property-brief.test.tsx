import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter, Route, Routes, useNavigate } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import PropertyBrief from '@/pages/PropertyBrief';
import { ApiError } from '@/api/client';
import { propertyBriefApi, type PropertyBriefView } from '@/api/propertyBrief';
import type { EvidenceClaim } from '@/api/propertyEvidence';

const auth = vi.hoisted(() => ({ user: { id: 'u1' }, organizationId: 'org1', role: 'editor', isDemo: false }));
vi.mock('@/contexts/AuthContext', () => ({ useAuth: () => auth }));
vi.mock('@/components/Layout', () => ({ Layout: ({ children }: { children: React.ReactNode }) => <main>{children}</main> }));
vi.mock('@/api/propertyBrief', () => ({ propertyBriefApi: { get: vi.fn(), export: vi.fn() } }));
const claim: EvidenceClaim = { id: 'c1', origin: 'manual', fact_key: 'unit_count', value: 24, source_name: 'Synthetic document', source_reference: '<script>unsafe()</script>', checked_date: '2026-12-20', as_of_date: '2026-01-01', note: null, property_match: 'unconfirmed', created_at: '2026-12-20T12:00:00Z', created_by: 'u1', independently_verified: false, withdrawn_at: null, withdrawn_by: null, withdrawal_reason: null, warnings: ['unconfirmed_match'] };
function data(): PropertyBriefView {
  return { evidence: { property: { id: 'p1', address: '100 Synthetic Street', city: 'Columbus', state: 'OH', county: null, zip_code: null, parcel_id: null, unit_count: 0, owner_of_record: null, source_name: null, source_record_id: null, source_reference: null, checked_date: null, created_at: '2026-12-20', evidence_status: 'unreviewed', independently_verified: false },
    buy_box: { id: 'b1', name: 'Synthetic zero criteria', state: 'OH', county: null, min_units: 0, max_units: 0, version: 2, created_at: '2026-12-20', updated_at: '2026-12-20' }, recorded_fit: { status: 'fit', checks: [{ criterion: 'unit_count', status: 'match', actual: 0, expected: '0–0', explanation: 'Recorded unit count 0 meets 0–0 units, inclusive.' }], buy_box_id: 'b1', buy_box_version: 2, method: 'property-buy-box-v1' },
    claims: [claim, { ...claim, id: 'c2', value: 30, withdrawn_at: '2026-12-24T00:00:00Z', withdrawn_by: 'u1', withdrawal_reason: 'Synthetic correction' }], facts: [{ fact_key: 'unit_count', label: 'Unit count', status: 'conflict', values: [{ value: 0, claim_ids: ['import:p1:unit_count'] }, { value: 24, claim_ids: ['c1'] }], warnings: [] }, { fact_key: 'owner_of_record', label: 'Owner of record', status: 'missing', values: [], warnings: [] }], summary: { missing_fact_keys: ['owner_of_record'], conflicting_fact_keys: ['unit_count'], unconfirmed_fact_keys: ['unit_count'], recheck_due_claim_ids: [], active_claim_count: 2, withdrawn_claim_count: 1 }, coverage: { development: { status: 'not_connected', explanation: 'Permit records not connected; activity unknown.' }, financing: { status: 'not_connected', explanation: 'Loan histories not connected; financing unknown.' } }, coverage_complete: true, as_of_date: '2026-12-25', recheck_after_days: 90, read_contract: 'sqlite_snapshot_read', method: 'property-evidence-v1', snapshot_fingerprint: 'e'.repeat(64) },
    review: { status: 'follow_up', version: 3, note: 'Synthetic next document check', follow_up_date: '2027-01-01', updated_at: '2026-12-25T00:00:00Z' }, next_steps: [{ code: 'review_conflict', explanation: 'Compare the original unit-count documents.', fact_key: 'unit_count', claim_ids: ['c1'] }], method: 'property-brief-v1', snapshot_fingerprint: 'a'.repeat(64) };
}
function Navigate() { const navigate = useNavigate(); return <button onClick={() => navigate('/property-brief/p2')}>Open another property</button>; }
function mount() { const client = new QueryClient({ defaultOptions: { queries: { retry: false } } }); return render(<PropertyBrief />, { wrapper: ({ children }) => <MemoryRouter initialEntries={['/property-brief/p1']}><QueryClientProvider client={client}><Navigate /><Routes><Route path="/property-brief/:propertyId" element={children} /></Routes></QueryClientProvider></MemoryRouter> }); }
const button = (name: string) => screen.getByRole('button', { name });
async function ready() { await screen.findByRole('region', { name: 'Brief snapshot' }); await waitFor(() => expect(button('Export brief Markdown')).toBeEnabled()); }
function mockDownload() { const create = vi.fn().mockReturnValue('blob:synthetic'); Object.defineProperty(URL, 'createObjectURL', { configurable: true, value: create }); Object.defineProperty(URL, 'revokeObjectURL', { configurable: true, value: vi.fn() }); vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {}); return create; }
function deferred<T>() { let resolve!: (value: T) => void; const promise = new Promise<T>(r => { resolve = r; }); return { promise, resolve }; }

describe('Property brief', () => {
  beforeEach(() => { vi.resetAllMocks(); auth.user.id = 'u1'; auth.organizationId = 'org1'; auth.role = 'editor'; auth.isDemo = false; vi.mocked(propertyBriefApi.get).mockResolvedValue(data()); vi.mocked(propertyBriefApi.export).mockResolvedValue({ blob: new Blob(['synthetic']), filename: 'brief.md', exportedCount: null, omittedCount: null }); });
  afterEach(() => { cleanup(); vi.restoreAllMocks(); });
  it('joins recorded zero-based fit, conflicts, missing facts, review and next steps without a verdict', async () => {
    mount(); await ready();
    expect(screen.getByText('Units: 0 · County: Unknown')).toBeInTheDocument();
    expect(within(screen.getByRole('region', { name: 'Brief buy-box fit' })).getByText('Fits stated criteria')).toBeInTheDocument();
    expect(screen.getByText('Synthetic zero criteria · version 2')).toBeInTheDocument();
    expect(screen.getByText('Recorded unit count 0 meets 0–0 units, inclusive.')).toBeInTheDocument();
    const units = screen.getByRole('article', { name: 'Unit count' }); expect(within(units).getByText('Recorded value: 0')).toBeInTheDocument(); expect(within(units).getByText('Recorded value: 24')).toBeInTheDocument(); expect(within(units).getByText('Conflicting recorded values')).toBeInTheDocument();
    expect(within(screen.getByRole('article', { name: 'Owner of record' })).getByText('Missing fact')).toBeInTheDocument();
    expect(screen.getByText('Review status: Follow-up')).toBeInTheDocument(); expect(screen.getByText('Follow-up date: 2027-01-01')).toBeInTheDocument(); expect(screen.getByText('Review note: Synthetic next document check')).toBeInTheDocument();
    expect(screen.getByText('Compare the original unit-count documents.')).toBeInTheDocument(); expect(screen.getByText('Related sources: 1 recorded claim; see source history.')).toBeInTheDocument(); expect(screen.getAllByText('Not connected · Unknown')).toHaveLength(2);
    expect(screen.queryByRole('textbox')).not.toBeInTheDocument(); expect(screen.getByText(/No investment verdict or underwriting change/)).toBeInTheDocument();
  });
  it('retains checked/as-of dates and withdrawn originals while rendering source references as inert text', async () => {
    mount(); await ready(); const sources = screen.getByRole('region', { name: 'Brief sources and history' });
    expect(within(sources).getByText('Unit count: 30 · Withdrawn · Synthetic document')).toBeInTheDocument();
    fireEvent.click(within(sources).getByText('Unit count: 24 · Active · Synthetic document'));
    expect(within(sources).getAllByText('Checked: 2026-12-20 · Fact as of: 2026-01-01')).toHaveLength(2);
    expect(within(sources).getAllByText('Reference: <script>unsafe()</script>')).toHaveLength(2); expect(document.querySelector('script')).toBeNull();
    expect(within(sources).getByText('Withdrawal reason: Synthetic correction')).toBeInTheDocument(); expect(within(sources).getByText(/Original values and sources remain/)).toBeInTheDocument();
  });
  it('never describes absent visible values as missing when evidence is incomplete', async () => {
    const view = data(); view.evidence.coverage_complete = false; view.evidence.facts[1].status = 'incomplete'; vi.mocked(propertyBriefApi.get).mockResolvedValue(view);
    mount(); await ready(); expect(screen.getByRole('alert')).toHaveTextContent('Evidence is incomplete'); expect(screen.getByText('No value is visible in this incomplete view.')).toBeInTheDocument(); expect(screen.queryByText('Missing fact')).not.toBeInTheDocument();
  });
  it.each(['excluded', 'unknown', 'not_configured'] as const)('shows %s recorded-fit states distinctly', async status => {
    const view = data(); view.evidence.recorded_fit.status = status; if (status === 'not_configured') view.evidence.buy_box = null; vi.mocked(propertyBriefApi.get).mockResolvedValue(view);
    mount(); await ready(); const text = { excluded: 'Excluded by stated criteria', unknown: 'Unknown', not_configured: 'No saved buy box' }[status]; expect(within(screen.getByRole('region', { name: 'Brief buy-box fit' })).getByText(text)).toBeInTheDocument();
  });
  it('binds both export formats to the displayed fingerprint without refreshing', async () => {
    const create = mockDownload(); mount(); await ready(); fireEvent.click(button('Export brief Markdown'));
    await screen.findByText('Exported the displayed brief snapshot as Markdown.'); expect(propertyBriefApi.export).toHaveBeenLastCalledWith('p1', 'a'.repeat(64), 'markdown');
    fireEvent.click(button('Export brief JSON')); await screen.findByText('Exported the displayed brief snapshot as JSON.'); expect(propertyBriefApi.export).toHaveBeenLastCalledWith('p1', 'a'.repeat(64), 'json'); expect(create).toHaveBeenCalledTimes(2); expect(propertyBriefApi.get).toHaveBeenCalledTimes(1);
  });
  it('blocks every export after 409 until explicit successful refresh supplies a new snapshot', async () => {
    mockDownload(); vi.mocked(propertyBriefApi.export).mockRejectedValueOnce(new ApiError('Changed', 409)); mount(); await ready(); fireEvent.click(button('Export brief Markdown'));
    expect(await screen.findByRole('alert')).toHaveTextContent('changed before export'); expect(button('Export brief Markdown')).toBeDisabled(); expect(button('Export brief JSON')).toBeDisabled(); expect(propertyBriefApi.get).toHaveBeenCalledTimes(1);
    const updated = data(); updated.snapshot_fingerprint = 'b'.repeat(64); vi.mocked(propertyBriefApi.get).mockResolvedValueOnce(updated);
    fireEvent.click(button('Refresh brief')); await screen.findByText('Brief refreshed. Review the new snapshot before exporting.'); expect(button('Export brief JSON')).toBeEnabled(); fireEvent.click(button('Export brief JSON'));
    await screen.findByText('Exported the displayed brief snapshot as JSON.'); expect(propertyBriefApi.export).toHaveBeenLastCalledWith('p1', 'b'.repeat(64), 'json');
  });
  it('hides old content and prevents export when refresh fails, retaining recovery', async () => {
    mount(); await ready(); vi.mocked(propertyBriefApi.get).mockRejectedValueOnce(new Error('Offline')); fireEvent.click(button('Refresh brief'));
    await screen.findByText('Could not load property brief. Previously loaded content is hidden; use Refresh brief to retry.'); expect(screen.queryByRole('region', { name: 'Brief snapshot' })).not.toBeInTheDocument(); expect(button('Export brief Markdown')).toBeDisabled();
    fireEvent.click(button('Refresh brief')); await screen.findByText('Brief refreshed. Review the new snapshot before exporting.'); expect(button('Export brief Markdown')).toBeEnabled();
  });
  it('supports private viewers without rendering write controls', async () => {
    auth.role = 'viewer'; mount(); await ready(); expect(button('Export brief Markdown')).toBeEnabled(); expect(screen.queryByRole('textbox')).not.toBeInTheDocument(); expect(screen.queryByRole('button', { name: 'Save property' })).not.toBeInTheDocument();
  });
  it('does not fetch a brief in the public demo', () => {
    auth.isDemo = true; mount(); expect(screen.getByRole('status')).toHaveTextContent('Sign in to a private workspace'); expect(propertyBriefApi.get).not.toHaveBeenCalled(); expect(screen.queryByRole('button', { name: 'Export brief Markdown' })).not.toBeInTheDocument();
  });
  it('handles a missing or forbidden property with an explicit retry', async () => {
    vi.mocked(propertyBriefApi.get).mockRejectedValueOnce(new ApiError('Property not found', 404)); mount(); expect(await screen.findByRole('alert')).toHaveTextContent('Could not load property brief'); expect(button('Export brief JSON')).toBeDisabled(); fireEvent.click(button('Refresh brief')); await ready();
  });
  it('discards a late property response when navigation changes the selector', async () => {
    const first = deferred<PropertyBriefView>(); vi.mocked(propertyBriefApi.get).mockImplementation(id => id === 'p1' ? first.promise : Promise.resolve({ ...data(), evidence: { ...data().evidence, property: { ...data().evidence.property, id: 'p2', address: 'Second synthetic property' } } }));
    mount(); await waitFor(() => expect(propertyBriefApi.get).toHaveBeenCalledWith('p1')); fireEvent.click(button('Open another property')); await screen.findByText('Second synthetic property'); await act(async () => { first.resolve(data()); }); expect(screen.queryByText('100 Synthetic Street')).not.toBeInTheDocument(); expect(screen.getByText('Second synthetic property')).toBeInTheDocument();
  });
  it('discards a late load from the previous workspace', async () => {
    const old = deferred<PropertyBriefView>(); vi.mocked(propertyBriefApi.get).mockReturnValueOnce(old.promise); const rendered = mount(); await waitFor(() => expect(propertyBriefApi.get).toHaveBeenCalledTimes(1));
    auth.organizationId = 'org2'; vi.mocked(propertyBriefApi.get).mockResolvedValueOnce({ ...data(), evidence: { ...data().evidence, property: { ...data().evidence.property, address: 'New workspace property' } } }); rendered.rerender(<PropertyBrief />); await screen.findByText('New workspace property');
    await act(async () => { old.resolve(data()); }); expect(screen.queryByText('100 Synthetic Street')).not.toBeInTheDocument(); expect(screen.getByText('New workspace property')).toBeInTheDocument();
  });
  it('suppresses an in-flight download after switching workspace', async () => {
    const file = deferred<Awaited<ReturnType<typeof propertyBriefApi.export>>>(); const create = mockDownload(); vi.mocked(propertyBriefApi.export).mockReturnValueOnce(file.promise); const rendered = mount(); await ready(); fireEvent.click(button('Export brief Markdown'));
    auth.organizationId = 'org2'; vi.mocked(propertyBriefApi.get).mockResolvedValueOnce({ ...data(), evidence: { ...data().evidence, property: { ...data().evidence.property, address: 'Other workspace property' } } }); rendered.rerender(<PropertyBrief />); await screen.findByText('Other workspace property');
    await act(async () => { file.resolve({ blob: new Blob(['old']), filename: 'old.md', exportedCount: null, omittedCount: null }); }); expect(create).not.toHaveBeenCalled(); expect(screen.queryByText('100 Synthetic Street')).not.toBeInTheDocument();
  });
  it('ignores a download completed after leaving the brief', async () => {
    const file = deferred<Awaited<ReturnType<typeof propertyBriefApi.export>>>(); const create = mockDownload(); vi.mocked(propertyBriefApi.export).mockReturnValueOnce(file.promise); const rendered = mount(); await ready(); fireEvent.click(button('Export brief Markdown')); rendered.unmount(); await act(async () => { file.resolve({ blob: new Blob(['old']), filename: 'old.md', exportedCount: null, omittedCount: null }); }); expect(create).not.toHaveBeenCalled();
  });
});
