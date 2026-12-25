import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter, Route, Routes, useNavigate } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import PropertyEvidence from '@/pages/PropertyEvidence';
import { ApiError } from '@/api/client';
import { propertyEvidenceApi, type EvidenceClaim, type PropertyEvidenceView } from '@/api/propertyEvidence';

const auth = vi.hoisted(() => ({ user: { id: 'u1' }, organizationId: 'org1', role: 'editor', isDemo: false }));
vi.mock('@/contexts/AuthContext', () => ({ useAuth: () => auth }));
vi.mock('@/components/Layout', () => ({ Layout: ({ children }: { children: React.ReactNode }) => <main>{children}</main> }));
vi.mock('@/api/propertyEvidence', async original => {
  const actual = await original<typeof import('@/api/propertyEvidence')>();
  return { ...actual, propertyEvidenceApi: { get: vi.fn(), add: vi.fn(), withdraw: vi.fn(), export: vi.fn() } };
});
const baseClaim: EvidenceClaim = { id: 'import:p1:unit_count', origin: 'csv_import', fact_key: 'unit_count', value: 0,
  source_name: null, source_reference: 'javascript:alert(1)', checked_date: null, as_of_date: null, note: null,
  property_match: 'unconfirmed', created_at: '2026-12-20T12:00:00Z', created_by: 'u1', independently_verified: false,
  withdrawn_at: null, withdrawn_by: null, withdrawal_reason: null, warnings: ['missing_checked_date'] };
const manualClaim: EvidenceClaim = { ...baseClaim, id: 'c1', origin: 'manual', value: 24, source_name: 'Synthetic document',
  source_reference: 'document: page 2', checked_date: '2026-12-20', as_of_date: '2026-01-01', warnings: ['unconfirmed_match'] };
function data(): PropertyEvidenceView {
  return { property: { id: 'p1', address: '100 Synthetic Street', city: 'Columbus', state: 'OH', county: null, zip_code: null,
    parcel_id: null, unit_count: 0, owner_of_record: null, source_name: null, source_record_id: null, source_reference: null,
    checked_date: null, created_at: '2026-12-20', evidence_status: 'unreviewed', independently_verified: false },
    buy_box: null, recorded_fit: { status: 'not_configured', checks: [], buy_box_id: null, buy_box_version: null, method: 'property-buy-box-v1' },
    claims: [baseClaim, manualClaim], facts: [
      { fact_key: 'unit_count', label: 'Unit count', status: 'conflict', values: [{ value: 0, claim_ids: [baseClaim.id] }, { value: 24, claim_ids: ['c1'] }], warnings: ['imported_row_source_association'] },
      { fact_key: 'owner_of_record', label: 'Owner of record', status: 'missing', values: [], warnings: [] },
    ], summary: { missing_fact_keys: ['owner_of_record'], conflicting_fact_keys: ['unit_count'], unconfirmed_fact_keys: ['unit_count'], recheck_due_claim_ids: [], active_claim_count: 2, withdrawn_claim_count: 0 },
    coverage: { development: { status: 'not_connected', explanation: 'Permit records are not connected; development activity is unknown.' }, financing: { status: 'not_connected', explanation: 'Loan histories are not connected; financing evidence is unknown.' } },
    read_contract: 'Current recorded workspace view.', recheck_after_days: 90, as_of_date: '2026-12-25', method: 'property-evidence-v1', snapshot_fingerprint: 'f'.repeat(64), coverage_complete: true };
}
function TestNavigation() { const navigate = useNavigate(); return <button onClick={() => navigate('/property-evidence/p2')}>Open other property</button>; }
function mount() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<PropertyEvidence />, { wrapper: ({ children }) => <MemoryRouter initialEntries={['/property-evidence/p1']}><QueryClientProvider client={client}><TestNavigation /><Routes><Route path="/property-evidence/:propertyId" element={children} /></Routes></QueryClientProvider></MemoryRouter> });
}
const input = (name: string) => screen.getByLabelText(name, { exact: true });
async function ready() { await screen.findByRole('region', { name: 'Evidence snapshot' }); }
function fillClaim(value = '0') { fireEvent.change(input('Recorded value'), { target: { value } }); fireEvent.change(input('Source reference'), { target: { value: 'document: new source' } }); }

describe('Unified property evidence view', () => {
  beforeEach(() => {
    vi.resetAllMocks(); auth.organizationId = 'org1'; auth.role = 'editor'; auth.isDemo = false;
    vi.mocked(propertyEvidenceApi.get).mockResolvedValue(data());
    vi.mocked(propertyEvidenceApi.add).mockResolvedValue({ claim: manualClaim, created: true });
    vi.mocked(propertyEvidenceApi.withdraw).mockResolvedValue({ claim: { ...manualClaim, withdrawn_at: '2026-12-25' }, changed: true });
  });
  afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

  it('shows competing zero/value sources, missing facts and unconnected research without upgrading verification', async () => {
    mount(); await ready();
    const units = screen.getByRole('article', { name: 'Unit count' });
    expect(within(units).getByText('Conflicting recorded values')).toBeInTheDocument();
    expect(within(units).getByText('Recorded value: 0')).toBeInTheDocument();
    expect(within(units).getByText('Recorded value: 24')).toBeInTheDocument();
    expect(within(units).getByText(/Recency does not resolve/)).toBeInTheDocument();
    expect(within(screen.getByRole('article', { name: 'Owner of record' })).getByText('Missing fact')).toBeInTheDocument();
    expect(screen.getByText('Permit records are not connected; development activity is unknown.')).toBeInTheDocument();
    expect(screen.getByText('Loan histories are not connected; financing evidence is unknown.')).toBeInTheDocument();
    expect(screen.getByText('Reference: javascript:alert(1)')).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: /javascript/ })).not.toBeInTheDocument();
    expect(screen.getByText(/Checked: 2026-12-20 · Fact as of: 2026-01-01/)).toBeInTheDocument();
    expect(screen.getByText(/Date checked is missing/)).toBeInTheDocument();
    expect(screen.getByText(/Buy-box fit from imported facts/)).toBeInTheDocument();
  });

  it('records a known zero with separate checked/as-of dates and keeps imported facts unchanged', async () => {
    mount(); await ready(); fillClaim();
    fireEvent.change(input('Date checked'), { target: { value: '2026-12-20' } });
    fireEvent.change(input('Fact as-of date'), { target: { value: '2026-01-01' } });
    fireEvent.click(screen.getByRole('button', { name: 'Record evidence claim' }));
    await waitFor(() => expect(propertyEvidenceApi.add).toHaveBeenCalledWith('p1', expect.objectContaining({ fact_key: 'unit_count', value: 0, checked_date: '2026-12-20', as_of_date: '2026-01-01', property_match: 'unconfirmed' })));
    expect(await screen.findByText('Recorded unreviewed evidence. Imported facts and buy-box inputs were not changed.')).toBeInTheDocument();
  });

  it('requires a value instead of inventing a fact and preserves a rejected claim draft', async () => {
    mount(); await ready(); fireEvent.click(screen.getByRole('button', { name: 'Record evidence claim' }));
    expect(screen.getByRole('alert')).toHaveTextContent(/Enter a recorded value/); expect(propertyEvidenceApi.add).not.toHaveBeenCalled();
    fillClaim('24'); vi.mocked(propertyEvidenceApi.add).mockRejectedValueOnce(new ApiError('Source date is invalid.', 422));
    fireEvent.click(screen.getByRole('button', { name: 'Record evidence claim' }));
    expect(await screen.findByText('Source date is invalid.')).toBeInTheDocument(); expect(input('Recorded value')).toHaveValue('24');
  });

  it('never reports an identical withdrawn claim as new active evidence', async () => {
    vi.mocked(propertyEvidenceApi.add).mockResolvedValueOnce({ claim: { ...manualClaim, withdrawn_at: '2026-12-24' }, created: false });
    mount(); await ready(); fillClaim('24'); fireEvent.click(screen.getByRole('button', { name: 'Record evidence claim' }));
    expect(await screen.findByText('Identical evidence already exists in withdrawn history. It was not reactivated.')).toBeInTheDocument();
    expect(screen.queryByText(/^Recorded unreviewed evidence\./)).not.toBeInTheDocument();
  });

  it('requires a reason and keeps withdrawn source/value history visible after refresh', async () => {
    mount(); await ready(); const card = screen.getByRole('article', { name: 'Evidence c1' });
    fireEvent.click(within(card).getByRole('button', { name: 'Withdraw evidence c1' }));
    expect(screen.getByRole('alert')).toHaveTextContent(/Enter a withdrawal reason/);
    fireEvent.change(input('Withdrawal reason for c1'), { target: { value: 'Wrong property reference' } });
    const next = data(); next.claims[1] = { ...manualClaim, withdrawn_at: '2026-12-25T12:00:00Z', withdrawal_reason: 'Wrong property reference' };
    next.facts[0] = { ...next.facts[0], status: 'recorded', values: [{ value: 0, claim_ids: [baseClaim.id] }] };
    next.summary.withdrawn_claim_count = 1; next.summary.active_claim_count = 1;
    vi.mocked(propertyEvidenceApi.get).mockResolvedValue(next);
    fireEvent.click(within(card).getByRole('button', { name: 'Withdraw evidence c1' }));
    await waitFor(() => expect(propertyEvidenceApi.withdraw).toHaveBeenCalledWith('p1', 'c1', 'Wrong property reference'));
    expect(await screen.findByText('Withdrawal reason: Wrong property reference')).toBeInTheDocument();
    expect(screen.getByText('Original value and sources remain in history.')).toBeInTheDocument();
    expect(screen.getByText('Reference: document: page 2')).toBeInTheDocument();
  });

  it('binds exports to the displayed fingerprint and refuses stale export without clearing the draft', async () => {
    mount(); await ready(); fillClaim('42');
    vi.mocked(propertyEvidenceApi.export).mockRejectedValueOnce(new ApiError('stale', 409));
    fireEvent.click(screen.getByRole('button', { name: 'Export evidence JSON' }));
    await waitFor(() => expect(propertyEvidenceApi.export).toHaveBeenCalledWith('p1', 'f'.repeat(64)));
    expect(await screen.findByText(/Evidence changed before export/)).toBeInTheDocument();
    expect(input('Recorded value')).toHaveValue('42');
    expect(propertyEvidenceApi.get).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByRole('button', { name: 'Refresh evidence' }));
    expect(await screen.findByText('Evidence refreshed. Your draft is preserved.')).toBeInTheDocument();
    expect(input('Recorded value')).toHaveValue('42');
  });

  it('exports a successful snapshot only after the bound server response', async () => {
    const create = vi.fn().mockReturnValue('blob:synthetic'); Object.defineProperty(URL, 'createObjectURL', { configurable: true, value: create });
    Object.defineProperty(URL, 'revokeObjectURL', { configurable: true, value: vi.fn() });
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});
    vi.mocked(propertyEvidenceApi.export).mockResolvedValueOnce({ blob: new Blob(['{}']), filename: 'snapshot.json', exportedCount: null, omittedCount: null });
    mount(); await ready(); fireEvent.click(screen.getByRole('button', { name: 'Export evidence JSON' }));
    expect(await screen.findByText('Exported the displayed evidence snapshot with sources, conflicts and missing facts.')).toBeInTheDocument();
    expect(create).toHaveBeenCalledTimes(1); expect(click).toHaveBeenCalledTimes(1);
  });

  it('keeps incomplete coverage explicit rather than treating hidden facts as absent', async () => {
    const partial = data(); partial.coverage_complete = false; partial.facts[1] = { ...partial.facts[1], status: 'incomplete' };
    vi.mocked(propertyEvidenceApi.get).mockResolvedValueOnce(partial);
    mount(); await ready();
    expect(screen.getByRole('alert')).toHaveTextContent(/Additional evidence may change missing\/conflict status/);
    const owner = screen.getByRole('article', { name: 'Owner of record' });
    expect(within(owner).getByText('Incomplete evidence')).toBeInTheDocument();
    expect(within(owner).queryByText('Missing fact')).not.toBeInTheDocument();
  });

  it('allows viewers to read but disables evidence mutations', async () => {
    auth.role = 'viewer'; mount(); await ready();
    expect(screen.getByText(/You have read-only access/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Record evidence claim' })).toBeDisabled();
    expect(screen.queryByRole('button', { name: 'Withdraw evidence c1' })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Export evidence JSON' })).toBeEnabled();
    expect(propertyEvidenceApi.add).not.toHaveBeenCalled();
  });

  it('does not fetch or expose private evidence controls in the public demo', () => {
    auth.isDemo = true; mount();
    expect(screen.getByText(/Sign in to a private workspace/)).toBeInTheDocument();
    expect(propertyEvidenceApi.get).not.toHaveBeenCalled();
    expect(screen.queryByRole('button', { name: 'Record evidence claim' })).not.toBeInTheDocument();
  });

  it('hides stale fact cards after a failed refresh while preserving the draft', async () => {
    vi.mocked(propertyEvidenceApi.get).mockResolvedValueOnce(data()).mockRejectedValueOnce(new Error('offline'));
    mount(); await ready(); fillClaim('24'); fireEvent.click(screen.getByRole('button', { name: 'Refresh evidence' }));
    expect(await screen.findByText(/Previously loaded facts are hidden/)).toBeInTheDocument();
    expect(screen.queryByRole('region', { name: 'Property facts' })).not.toBeInTheDocument();
    expect(input('Recorded value')).toHaveValue('24');
    expect(screen.getByRole('button', { name: 'Export evidence JSON' })).toBeDisabled();
  });

  it('never displays a late response from another property after navigation', async () => {
    let resolve!: (value: PropertyEvidenceView) => void;
    const second = data(); second.property = { ...second.property, id: 'p2', address: '200 Another Synthetic Street' };
    vi.mocked(propertyEvidenceApi.get).mockReturnValueOnce(new Promise(done => { resolve = done; })).mockResolvedValueOnce(second);
    mount(); fireEvent.click(screen.getByRole('button', { name: 'Open other property' }));
    expect(await screen.findByText('200 Another Synthetic Street')).toBeInTheDocument();
    await act(async () => { resolve(data()); });
    expect(screen.queryByText('100 Synthetic Street')).not.toBeInTheDocument();
    expect(propertyEvidenceApi.get).toHaveBeenCalledWith('p2');
  });

  it('discards a pending write completion after the active workspace changes', async () => {
    let resolve!: (value: Awaited<ReturnType<typeof propertyEvidenceApi.add>>) => void;
    vi.mocked(propertyEvidenceApi.add).mockReturnValueOnce(new Promise(done => { resolve = done; }));
    const component = mount(); await ready(); fillClaim('24'); fireEvent.click(screen.getByRole('button', { name: 'Record evidence claim' }));
    auth.organizationId = 'org2'; component.rerender(<PropertyEvidence />);
    await act(async () => { resolve({ claim: manualClaim, created: true }); });
    expect(screen.queryByText(/^Recorded unreviewed evidence\./)).not.toBeInTheDocument();
    expect(input('Recorded value')).toHaveValue('');
  });
});
