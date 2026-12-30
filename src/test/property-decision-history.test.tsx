import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import PropertyReview from '@/pages/PropertyReview';
import { ApiError } from '@/api/client';
import { propertyReviewApi, type PropertyDecisionBasis, type PropertyDecisionSummary, type PropertyReviewState } from '@/api/propertyReview';
import type { ResearchProperty } from '@/api/propertyIntake';
const auth = vi.hoisted(() => ({ user: { id: 'user-1' }, organizationId: 'org-1', role: 'editor', isDemo: false }));
vi.mock('@/contexts/AuthContext', () => ({ useAuth: () => auth }));
vi.mock('@/components/Layout', () => ({ Layout: ({ children }: { children: React.ReactNode }) => <main>{children}</main> }));
vi.mock('@/api/propertyReview', async importOriginal => {
  const original = await importOriginal<typeof import('@/api/propertyReview')>();
  return { ...original, propertyReviewApi: { list: vi.fn(), save: vi.fn(), decisionBasis: vi.fn(), history: vi.fn(), exportHistory: vi.fn() } };
});
const property: ResearchProperty = { id: 'p1', address: 'SYNTHETIC original property', city: 'Columbus', state: 'OH', zip_code: null, county: 'Franklin', parcel_id: null, unit_count: 24, owner_of_record: null, source_name: 'Synthetic CSV', source_record_id: null, source_reference: null, checked_date: '2026-12-25', evidence_status: 'unreviewed', independently_verified: false, created_at: '2026-12-25T00:00:00Z' };
const initial: PropertyReviewState = { status: 'unreviewed', version: 0, note: null, follow_up_date: null, updated_at: null };
let review: PropertyReviewState;
let fingerprint: string;
function basis(): PropertyDecisionBasis {
  return { basis_fingerprint: fingerprint, brief: {
    evidence: { property, buy_box: null, recorded_fit: { status: 'not_configured', checks: [], buy_box_id: null, buy_box_version: null, method: 'property-buy-box-v1' },
      facts: [{ fact_key: 'unit_count', label: 'Unit count', status: 'recorded', values: [{ value: 24, claim_ids: [] }], warnings: [] }], claims: [],
      summary: { missing_fact_keys: ['owner_of_record'], conflicting_fact_keys: [], unconfirmed_fact_keys: ['unit_count'], recheck_due_claim_ids: [], active_claim_count: 0, withdrawn_claim_count: 0 },
      coverage: { development: { status: 'not_connected', explanation: 'Not connected' }, financing: { status: 'not_connected', explanation: 'Not connected' } },
      read_contract: 'synthetic-consistent-read', recheck_after_days: 90, as_of_date: '2026-12-29', method: 'property-evidence-v1', snapshot_fingerprint: 'b'.repeat(64), coverage_complete: true },
    review: { ...review }, next_steps: [], method: 'property-brief-v1', snapshot_fingerprint: 'c'.repeat(64),
  } };
}
const historical: PropertyDecisionSummary = { id: 'event-1', property_id: 'p1', actor_id: 'synthetic-actor', recorded_at: '2026-12-29T00:00:00Z', review_version: 1, review_status: 'saved', acquisition_decision: null, rationale: 'Original rationale', investment_thesis: 'Original thesis', reason_codes: ['evidence_gap'], supersedes_event_id: null, evidence_fingerprint: 'a'.repeat(64), snapshot_sha256: 'd'.repeat(64), capture_basis: 'server_current_at_save', schema_version: 'property-decision-v1', method: 'property-decision-v1' };
function mount() { return render(<PropertyReview />, { wrapper: ({ children }) => <MemoryRouter><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{children}</QueryClientProvider></MemoryRouter> }); }
async function ready() { await screen.findByText('Review status: Unreviewed'); }
async function enableCapture() { fireEvent.click(screen.getByRole('checkbox', { name: 'Record an explicit acquisition decision' })); await waitFor(() => expect(screen.getByRole('button', { name: 'Save property' })).toBeEnabled()); }
const saveButton = () => screen.getByRole('button', { name: 'Save property' });
describe('Private acquisition decision capture and history', () => {
  beforeEach(() => {
    vi.resetAllMocks(); auth.user.id = 'user-1'; auth.organizationId = 'org-1'; auth.role = 'editor'; auth.isDemo = false; review = { ...initial }; fingerprint = 'a'.repeat(64);
    vi.mocked(propertyReviewApi.list).mockImplementation(async () => ({ items: [{ property, review: { ...review } }], has_more: false, limit: 50, offset: 0, next_offset: null }));
    vi.mocked(propertyReviewApi.decisionBasis).mockImplementation(async () => basis());
    vi.mocked(propertyReviewApi.history).mockResolvedValue({ items: [historical], has_more: false, limit: 50, offset: 0, next_offset: null });
    vi.mocked(propertyReviewApi.save).mockImplementation(async (_id, body) => { review = { status: body.status, version: body.expected_version + 1, note: body.note, follow_up_date: body.follow_up_date, updated_at: '2026-12-29T00:00:00Z' }; return { review }; });
  });
  afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
  it('loads an evidence basis and keeps saved separate from an optional acquisition decision', async () => {
    mount(); await ready(); expect(propertyReviewApi.decisionBasis).not.toHaveBeenCalled(); expect(propertyReviewApi.history).not.toHaveBeenCalled();
    await enableCapture();
    fireEvent.change(screen.getByLabelText('Decision rationale'), { target: { value: '  Verify the missing owner  ' } });
    fireEvent.change(screen.getByLabelText('Investment thesis (optional)'), { target: { value: 'Synthetic thesis' } });
    fireEvent.click(screen.getByRole('checkbox', { name: 'evidence gap' }));
    fireEvent.click(saveButton()); await screen.findByText('Review status: Saved');
    expect(propertyReviewApi.save).toHaveBeenCalledWith('p1', expect.objectContaining({ expected_version: 0, status: 'saved', decision_capture: expect.objectContaining({ expected_basis_fingerprint: 'a'.repeat(64), acquisition_decision: null, rationale: 'Verify the missing owner', investment_thesis: 'Synthetic thesis', reason_codes: ['evidence_gap'], supersedes_event_id: null, idempotency_key: expect.stringMatching(/^[A-Za-z0-9_-]{16,80}$/) }) }));
    expect(screen.getByText(/Saved does not mean pursued/)).toBeInTheDocument();
    expect(saveButton()).toBeDisabled();
  });
  it('reuses an intent key after transport failure and changes it for an edited intent', async () => {
    vi.mocked(propertyReviewApi.save).mockRejectedValue(new ApiError('Temporary failure', 503));
    mount(); await ready(); await enableCapture();
    fireEvent.change(screen.getByLabelText('Acquisition decision (optional)'), { target: { value: 'monitor' } });
    fireEvent.click(saveButton()); await screen.findByText(/Temporary failure/);
    await waitFor(() => expect(saveButton()).toBeEnabled()); fireEvent.click(saveButton());
    await waitFor(() => expect(propertyReviewApi.save).toHaveBeenCalledTimes(2));
    const first = vi.mocked(propertyReviewApi.save).mock.calls[0][1].decision_capture;
    expect(vi.mocked(propertyReviewApi.save).mock.calls[1][1].decision_capture).toEqual(first);
    await waitFor(() => expect(saveButton()).toBeEnabled()); fireEvent.change(screen.getByLabelText('Decision rationale'), { target: { value: 'A deliberate new rationale' } }); fireEvent.click(saveButton());
    await waitFor(() => expect(propertyReviewApi.save).toHaveBeenCalledTimes(3));
    expect(vi.mocked(propertyReviewApi.save).mock.calls[2][1].decision_capture?.idempotency_key).not.toBe(first?.idempotency_key);
  });
  it('preserves a stale draft and refreshes the version and evidence basis before saving', async () => {
    vi.mocked(propertyReviewApi.save).mockRejectedValueOnce(new ApiError('Evidence changed', 409));
    mount(); await ready(); await enableCapture(); fireEvent.change(screen.getByLabelText('Decision rationale'), { target: { value: 'Keep my rationale' } });
    fireEvent.click(saveButton()); expect(await screen.findByRole('alert')).toHaveTextContent('draft is preserved'); expect(saveButton()).toBeDisabled();
    fingerprint = 'e'.repeat(64); review = { ...initial, status: 'follow_up', version: 2, note: 'Other editor' };
    fireEvent.click(screen.getByRole('button', { name: 'Refresh decision evidence (preserve draft)' }));
    await waitFor(() => expect(saveButton()).toBeEnabled()); expect(screen.getByLabelText('Decision rationale')).toHaveValue('Keep my rationale');
    fireEvent.click(saveButton()); await screen.findByText('Review status: Saved');
    expect(propertyReviewApi.save).toHaveBeenLastCalledWith('p1', expect.objectContaining({ expected_version: 2, decision_capture: expect.objectContaining({ expected_basis_fingerprint: 'e'.repeat(64), rationale: 'Keep my rationale' }) }));
  });
  it('fails closed when evidence cannot load and keeps the draft during recovery', async () => {
    vi.mocked(propertyReviewApi.decisionBasis).mockRejectedValueOnce(new ApiError('Snapshot unavailable', 503));
    mount(); await ready(); fireEvent.click(screen.getByRole('checkbox', { name: 'Record an explicit acquisition decision' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Snapshot unavailable'); expect(saveButton()).toBeDisabled();
    fireEvent.change(screen.getByLabelText('Decision rationale'), { target: { value: 'Draft before recovery' } });
    fireEvent.click(screen.getByRole('button', { name: 'Refresh decision evidence (preserve draft)' })); await waitFor(() => expect(saveButton()).toBeEnabled());
    expect(screen.getByLabelText('Decision rationale')).toHaveValue('Draft before recovery'); expect(propertyReviewApi.save).not.toHaveBeenCalled();
  });
  it('loads bounded private history and selects a correction without changing the original event', async () => {
    mount(); await ready(); fireEvent.click(screen.getByRole('button', { name: 'Load decision history' }));
    const event = await screen.findByRole('listitem', { name: 'Decision version 1' }); expect(propertyReviewApi.history).toHaveBeenCalledWith('p1', 0);
    expect(within(event).getByText('Acquisition decision: Not specified')).toBeInTheDocument();
    expect(within(event).getByText(/Server state at save; no displayed-evidence attestation/)).toBeInTheDocument();
    fireEvent.click(within(event).getByRole('button', { name: 'Correct decision 1' })); await waitFor(() => expect(saveButton()).toBeEnabled());
    fireEvent.change(screen.getByLabelText('Acquisition decision (optional)'), { target: { value: 'reject' } }); fireEvent.click(saveButton()); await screen.findByText('Review status: Saved');
    expect(propertyReviewApi.save).toHaveBeenCalledWith('p1', expect.objectContaining({ decision_capture: expect.objectContaining({ supersedes_event_id: 'event-1', acquisition_decision: 'reject' }) }));
    expect(historical.rationale).toBe('Original rationale');
  });
  it('does not load capture controls for viewers or private history in demo mode', async () => {
    auth.role = 'viewer'; const view = mount(); await ready(); expect(screen.queryByRole('checkbox', { name: 'Record an explicit acquisition decision' })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Load decision history' })); const event = await screen.findByRole('listitem', { name: 'Decision version 1' }); expect(within(event).queryByRole('button', { name: 'Correct decision 1' })).not.toBeInTheDocument();
    view.unmount(); auth.isDemo = true; vi.mocked(propertyReviewApi.history).mockClear(); mount(); expect(propertyReviewApi.history).not.toHaveBeenCalled(); expect(screen.queryByRole('button', { name: 'Load decision history' })).not.toBeInTheDocument();
  });
  it('discards a late old-workspace evidence response', async () => {
    let resolve!: (value: PropertyDecisionBasis) => void;
    vi.mocked(propertyReviewApi.decisionBasis).mockReturnValueOnce(new Promise(done => { resolve = done; }));
    const view = mount(); await ready(); fireEvent.click(screen.getByRole('checkbox', { name: 'Record an explicit acquisition decision' })); auth.organizationId = 'org-2'; view.rerender(<PropertyReview />); await ready();
    await act(async () => { resolve(basis()); }); expect(screen.queryByText(/Basis fingerprint:/)).not.toBeInTheDocument(); expect(screen.getByRole('checkbox', { name: 'Record an explicit acquisition decision' })).not.toBeChecked();
  });
  it('reports a historical export failure without substituting current evidence', async () => {
    vi.mocked(propertyReviewApi.exportHistory).mockRejectedValue(new ApiError('Historical content unavailable', 503));
    mount(); await ready(); fireEvent.click(screen.getByRole('button', { name: 'Load decision history' })); const event = await screen.findByRole('listitem', { name: 'Decision version 1' });
    fireEvent.click(within(event).getByRole('button', { name: 'Export decision 1 JSON' })); expect(await screen.findByRole('alert')).toHaveTextContent('Historical content unavailable');
    expect(propertyReviewApi.exportHistory).toHaveBeenCalledWith('p1', 'event-1', 'json'); expect(propertyReviewApi.decisionBasis).not.toHaveBeenCalled();
  });
});
