import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import PropertyReview from '@/pages/PropertyReview';
import { ApiError } from '@/api/client';
import { propertyReviewApi, type PropertyReviewList, type PropertyReviewState } from '@/api/propertyReview';
import type { ResearchProperty } from '@/api/propertyIntake';
const auth = vi.hoisted(() => ({ user: { id: 'user-1' }, organizationId: 'org-1', role: 'editor', isDemo: false }));
vi.mock('@/contexts/AuthContext', () => ({ useAuth: () => auth }));
vi.mock('@/components/Layout', () => ({ Layout: ({ children }: { children: React.ReactNode }) => <main>{children}</main> }));
vi.mock('@/api/propertyReview', () => ({ propertyReviewApi: { list: vi.fn(), save: vi.fn() } }));
const property: ResearchProperty = { id: 'p1', address: '100 Synthetic Street', city: 'Columbus', state: 'OH', zip_code: null, county: null, parcel_id: null, unit_count: 0, owner_of_record: null, source_name: 'Synthetic CSV', source_record_id: null, source_reference: null, checked_date: '2026-12-25', evidence_status: 'unreviewed', independently_verified: false, created_at: '2026-12-25T00:00:00Z' };
const initial: PropertyReviewState = { status: 'unreviewed', version: 0, note: null, follow_up_date: null, updated_at: null };
let review: PropertyReviewState;
function data(value = review): PropertyReviewList { return { items: [{ property, review: value }], has_more: false, limit: 50, offset: 0, next_offset: null }; }
function mount() { return render(<PropertyReview />, { wrapper: ({ children }) => <MemoryRouter><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{children}</QueryClientProvider></MemoryRouter> }); }
async function ready() { await screen.findAllByText('Review status: Unreviewed'); await waitFor(() => expect(screen.getByRole('button', { name: 'Refresh queue (discard drafts)' })).toBeEnabled()); }
const button = (name: string) => screen.getByRole('button', { name });
describe('Property review queue', () => {
  beforeEach(() => {
    vi.resetAllMocks(); auth.user.id = 'user-1'; auth.organizationId = 'org-1'; auth.role = 'editor'; auth.isDemo = false; review = { ...initial };
    vi.mocked(propertyReviewApi.list).mockImplementation(async () => data());
    vi.mocked(propertyReviewApi.save).mockImplementation(async (_id, body) => {
      review = { status: body.status, version: body.expected_version + 1, note: body.note, follow_up_date: body.follow_up_date, updated_at: '2026-12-25T12:00:00Z' }; return { review };
    });
  });
  afterEach(() => { cleanup(); vi.restoreAllMocks(); });
  it('separates review decisions from evidence, preserving zero, sources and missing facts', async () => {
    mount(); await ready(); const card = screen.getByRole('article', { name: property.address });
    expect(within(card).getByText('Units: 0 · County: Unknown')).toBeInTheDocument();
    expect(within(card).getByText(/Source: Synthetic CSV · Checked: 2026-12-25/)).toBeInTheDocument();
    expect(within(card).getByText(/Evidence remains unreviewed and not independently verified/)).toBeInTheDocument();
    expect(within(card).getByRole('link', { name: 'View evidence' })).toHaveAttribute('href', '/property-evidence/p1');
    expect(screen.getByText(/does not verify evidence, create a deal or change underwriting/)).toBeInTheDocument();
    expect(propertyReviewApi.save).not.toHaveBeenCalled();
  });
  it('saves a note, dismisses and resets with the last saved version while clearing dates', async () => {
    mount(); await ready(); fireEvent.change(screen.getByLabelText('Review note'), { target: { value: '  Check the parcel  ' } });
    fireEvent.change(screen.getByLabelText('Follow-up date (optional)'), { target: { value: '2027-01-02' } });
    fireEvent.click(button('Save property')); await screen.findByText('Review status: Saved');
    await waitFor(() => expect(button('Dismiss property')).toBeEnabled());
    expect(propertyReviewApi.save).toHaveBeenLastCalledWith('p1', { status: 'saved', expected_version: 0, note: 'Check the parcel', follow_up_date: null });
    expect(screen.getByLabelText('Follow-up date (optional)')).toHaveValue('');
    fireEvent.click(button('Dismiss property')); await screen.findByText('Review status: Dismissed');
    await waitFor(() => expect(button('Reset to unreviewed')).toBeEnabled());
    fireEvent.click(button('Reset to unreviewed')); await screen.findByText('Review status: Unreviewed');
    expect(propertyReviewApi.save).toHaveBeenLastCalledWith('p1', { status: 'unreviewed', expected_version: 2, note: 'Check the parcel', follow_up_date: null });
  });
  it('stores follow-up dates as date-only and also allows an unscheduled follow-up', async () => {
    mount(); await ready(); fireEvent.change(screen.getByLabelText('Follow-up date (optional)'), { target: { value: '2026-12-31' } });
    fireEvent.click(button('Follow up')); await screen.findByText('Follow-up date: 2026-12-31');
    expect(propertyReviewApi.save).toHaveBeenLastCalledWith('p1', { status: 'follow_up', expected_version: 0, note: null, follow_up_date: '2026-12-31' });
    await waitFor(() => expect(button('Follow up')).toBeEnabled());
    fireEvent.change(screen.getByLabelText('Follow-up date (optional)'), { target: { value: '' } });
    fireEvent.click(button('Follow up')); await screen.findByText('Follow-up date: Not scheduled');
    expect(propertyReviewApi.save).toHaveBeenLastCalledWith('p1', expect.objectContaining({ expected_version: 1, follow_up_date: null }));
    expect(screen.getByText(/No reminder or outreach is sent/)).toBeInTheDocument();
  });
  it('preserves a stale draft until an explicit successful refresh discards it', async () => {
    vi.mocked(propertyReviewApi.save).mockRejectedValueOnce(new ApiError('Stale review', 409));
    mount(); await ready(); fireEvent.change(screen.getByLabelText('Review note'), { target: { value: 'My unsaved note' } });
    fireEvent.click(button('Dismiss property')); expect(await screen.findByRole('alert')).toHaveTextContent('Your draft is preserved');
    expect(screen.getByLabelText('Review note')).toHaveValue('My unsaved note'); expect(button('Save property')).toBeDisabled();
    review = { ...initial, status: 'saved', version: 2, note: 'Another editor' };
    fireEvent.click(button('Refresh queue (discard drafts)')); await screen.findByText('Queue refreshed. Unsaved review drafts were discarded.');
    expect(screen.getByLabelText('Review note')).toHaveValue('Another editor'); expect(screen.getByText('Review status: Saved')).toBeInTheDocument();
    await waitFor(() => expect(button('Save property')).toBeEnabled());
    fireEvent.click(button('Save property')); await screen.findByText('Review status saved: Saved.');
    expect(propertyReviewApi.save).toHaveBeenLastCalledWith('p1', expect.objectContaining({ expected_version: 2 }));
  });
  it('preserves unsaved notes on failed refresh and pauses writes until recovery', async () => {
    mount(); await ready(); fireEvent.change(screen.getByLabelText('Review note'), { target: { value: 'Keep this note' } });
    vi.mocked(propertyReviewApi.list).mockRejectedValueOnce(new Error('Offline'));
    fireEvent.click(button('Refresh queue (discard drafts)'));
    expect(await screen.findByRole('alert')).toHaveTextContent('Could not load or refresh');
    expect(screen.getByLabelText('Review note')).toHaveValue('Keep this note'); expect(button('Save property')).toBeDisabled();
    fireEvent.click(button('Refresh queue (discard drafts)')); await screen.findByText('Queue refreshed. Unsaved review drafts were discarded.');
    expect(screen.getByLabelText('Review note')).toHaveValue(''); expect(button('Save property')).toBeEnabled();
  });
  it('shows recoverable write errors without resetting the draft', async () => {
    vi.mocked(propertyReviewApi.save).mockRejectedValueOnce(new ApiError('Synthetic transport failure', 503));
    mount(); await ready(); fireEvent.change(screen.getByLabelText('Review note'), { target: { value: 'Keep mine' } });
    fireEvent.click(button('Save property')); expect(await screen.findByRole('alert')).toHaveTextContent('Synthetic transport failure');
    expect(screen.getByLabelText('Review note')).toHaveValue('Keep mine'); expect(button('Save property')).toBeEnabled();
  });
  it('keeps viewers read-only and displays saved notes and date without controls', async () => {
    auth.role = 'viewer'; review = { ...initial, status: 'follow_up', version: 3, note: 'Call county office', follow_up_date: '2027-01-01' };
    mount(); await screen.findByText('Review status: Follow-up');
    expect(screen.getByText('Review note: Call county office')).toBeInTheDocument();
    expect(screen.getByText('Follow-up date: 2027-01-01')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Save property' })).not.toBeInTheDocument();
    expect(screen.queryByLabelText('Review note')).not.toBeInTheDocument(); expect(propertyReviewApi.save).not.toHaveBeenCalled();
  });
  it('does not request private records or display controls in the public demo', () => {
    auth.isDemo = true; mount(); expect(propertyReviewApi.list).not.toHaveBeenCalled();
    expect(screen.getByText(/Sign in to a private workspace/)).toBeInTheDocument(); expect(screen.queryByRole('article')).not.toBeInTheDocument();
  });
  it('unlocks queue controls after a saved property leaves the active unreviewed filter', async () => {
    vi.mocked(propertyReviewApi.list).mockImplementation(async status => ({ ...data(), items: status === 'unreviewed' && review.status !== 'unreviewed' ? [] : data().items }));
    mount(); await ready(); fireEvent.change(screen.getByLabelText('Review status filter'), { target: { value: 'unreviewed' } });
    await waitFor(() => expect(propertyReviewApi.list).toHaveBeenCalledWith('unreviewed', 0));
    await waitFor(() => expect(button('Save property')).toBeEnabled());
    fireEvent.click(button('Save property')); await screen.findByText(/No properties in this review status/);
    expect(screen.getByLabelText('Review status filter')).toBeEnabled(); expect(button('Refresh queue (discard drafts)')).toBeEnabled();
    fireEvent.change(screen.getByLabelText('Review status filter'), { target: { value: 'saved' } });
    await screen.findByText('Review status: Saved'); expect(button('Dismiss property')).toBeEnabled();
  });
  it('pages bounded results and resets pagination when the status filter changes', async () => {
    vi.mocked(propertyReviewApi.list).mockImplementation(async (_status, offset) => ({ ...data(), offset: offset ?? 0, has_more: !offset, next_offset: offset ? null : 50 }));
    mount(); await ready(); fireEvent.click(button('Next reviews')); await screen.findByText('Showing 51–51 properties.');
    expect(propertyReviewApi.list).toHaveBeenLastCalledWith('all', 50);
    fireEvent.change(screen.getByLabelText('Review status filter'), { target: { value: 'dismissed' } });
    await screen.findByText('Showing 1–1 properties; more available.'); expect(propertyReviewApi.list).toHaveBeenLastCalledWith('dismissed', 0);
  });
  it('discards pending saves and old drafts after a workspace change', async () => {
    let resolve!: (value: { review: PropertyReviewState }) => void;
    vi.mocked(propertyReviewApi.save).mockReturnValueOnce(new Promise(done => { resolve = done; }));
    const view = mount(); await ready(); fireEvent.change(screen.getByLabelText('Review note'), { target: { value: 'Private old workspace note' } });
    fireEvent.click(button('Save property')); auth.organizationId = 'org-2';
    view.rerender(<PropertyReview />); await screen.findByText('Review status: Unreviewed');
    expect(screen.getByLabelText('Review note')).toHaveValue('');
    await act(async () => { resolve({ review: { ...initial, status: 'saved', version: 9, note: 'Old scope response' } }); });
    expect(screen.queryByText('Review status: Saved')).not.toBeInTheDocument();
    expect(screen.getByLabelText('Review note')).toHaveValue(''); expect(screen.getByLabelText('Review status filter')).toBeEnabled();
  });
  it('does not expose late records from an old filter response', async () => {
    let resolve!: (value: PropertyReviewList) => void;
    vi.mocked(propertyReviewApi.list).mockResolvedValueOnce(data()).mockReturnValueOnce(new Promise(done => { resolve = done; })).mockResolvedValueOnce({ ...data(), items: [] });
    mount(); await ready(); fireEvent.change(screen.getByLabelText('Review status filter'), { target: { value: 'saved' } });
    await waitFor(() => expect(propertyReviewApi.list).toHaveBeenCalledWith('saved', 0));
    fireEvent.change(screen.getByLabelText('Review status filter'), { target: { value: 'dismissed' } });
    await screen.findByText(/No properties in this review status/);
    await act(async () => { resolve(data({ ...initial, status: 'saved', version: 1 })); });
    expect(screen.queryByRole('article')).not.toBeInTheDocument(); expect(screen.getByLabelText('Review status filter')).toHaveValue('dismissed');
  });
  it('preserves another card draft when a save would move it off the server page', async () => {
    const other = { property: { ...property, id: 'p2', address: '200 Synthetic Street' }, review: { ...initial } };
    vi.mocked(propertyReviewApi.list).mockResolvedValueOnce({ ...data(), has_more: true, next_offset: 50, items: [...data().items, other] }).mockResolvedValue({ ...data(), items: [other] });
    mount(); await ready();
    const first = screen.getByRole('article', { name: property.address });
    fireEvent.change(within(first).getByLabelText('Review note'), { target: { value: 'Keep first property draft' } });
    fireEvent.change(within(first).getByLabelText('Follow-up date (optional)'), { target: { value: '2027-02-03' } });
    const second = screen.getByRole('article', { name: other.property.address });
    fireEvent.click(within(second).getByRole('button', { name: 'Save property' }));
    await within(second).findByText('Review status: Saved');
    expect(propertyReviewApi.list).toHaveBeenCalledTimes(1);
    expect(within(first).getByLabelText('Review note')).toHaveValue('Keep first property draft');
    expect(within(first).getByLabelText('Follow-up date (optional)')).toHaveValue('2027-02-03');
    expect(within(first).getByText('Review status: Unreviewed')).toBeInTheDocument();
    expect(within(first).getByRole('button', { name: 'Save property' })).toBeEnabled();
    expect(button('Next reviews')).toBeDisabled();
    expect(screen.getByText(/Other drafts are preserved/)).toBeInTheDocument();
  });
  it('removes only the changed card from a filtered page and keeps another draft', async () => {
    const other = { property: { ...property, id: 'p2', address: '200 Synthetic Street' }, review: { ...initial } };
    vi.mocked(propertyReviewApi.list).mockResolvedValue({ ...data(), items: [...data().items, other] });
    mount(); await ready(); fireEvent.change(screen.getByLabelText('Review status filter'), { target: { value: 'unreviewed' } });
    await waitFor(() => expect(propertyReviewApi.list).toHaveBeenCalledTimes(2));
    const first = await screen.findByRole('article', { name: property.address });
    fireEvent.change(within(first).getByLabelText('Review note'), { target: { value: 'Keep note A' } });
    fireEvent.change(within(first).getByLabelText('Follow-up date (optional)'), { target: { value: '2027-02-03' } });
    const second = screen.getByRole('article', { name: other.property.address });
    await waitFor(() => expect(within(second).getByRole('button', { name: 'Dismiss property' })).toBeEnabled());
    fireEvent.click(within(second).getByRole('button', { name: 'Dismiss property' }));
    await waitFor(() => expect(screen.queryByRole('article', { name: other.property.address })).not.toBeInTheDocument());
    expect(propertyReviewApi.list).toHaveBeenCalledTimes(2);
    expect(within(first).getByLabelText('Review note')).toHaveValue('Keep note A');
    expect(within(first).getByLabelText('Follow-up date (optional)')).toHaveValue('2027-02-03');
    expect(screen.getByLabelText('Review status filter')).toBeEnabled();
  });
});
