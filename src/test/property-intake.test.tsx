import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import PropertyIntake from '@/pages/PropertyIntake';
import { ApiError } from '@/api/client';
import { propertyIntakeApi, type IntakePreview, type ResearchProperty, type PropertyIntakeList } from '@/api/propertyIntake';

const auth = vi.hoisted(() => ({ user: { id: 'user-1' }, organizationId: 'org-1', role: 'editor', isDemo: false }));
vi.mock('@/contexts/AuthContext', () => ({ useAuth: () => auth }));
vi.mock('@/components/Layout', () => ({ Layout: ({ children }: { children: React.ReactNode }) => <main>{children}</main> }));
vi.mock('@/api/propertyIntake', () => ({ propertyIntakeApi: { list: vi.fn(), preview: vi.fn(), commit: vi.fn(), template: vi.fn(), export: vi.fn() } }));

const property = { id: 'p-1', address: '100 Synthetic Street', city: 'Columbus', state: 'OH', unit_count: 24,
  county: 'Franklin', parcel_id: 'SYNTHETIC-1', owner_of_record: null, source_name: null,
  source_record_id: null, source_reference: null, checked_date: null } as ResearchProperty;
const preview: IntakePreview = { file_sha256: 'file-digest', preview_fingerprint: 'snapshot-digest',
  summary: { new: 1, duplicate: 1, conflict: 1, invalid: 1 }, rows: [
    { row_number: 2, status: 'new', messages: [], property },
    { row_number: 3, status: 'duplicate', messages: ['Same property already saved.'], property },
    { row_number: 4, status: 'conflict', messages: ['Owner differs from saved record.'], property },
    { row_number: 5, status: 'invalid', messages: ['State is required.'], property: null },
  ] };

function list(items: ResearchProperty[]): PropertyIntakeList { return { items, has_more: false, limit: 100, offset: 0, next_offset: null }; }
function mount() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<PropertyIntake />, { wrapper: ({ children }) => <MemoryRouter><QueryClientProvider client={client}>{children}</QueryClientProvider></MemoryRouter> });
}
function selectFile(name = 'properties.csv') {
  const file = new File(['address,city,state\n100 Synthetic Street,Columbus,OH'], name, { type: 'text/csv' });
  fireEvent.change(screen.getByLabelText('Property CSV'), { target: { files: [file] } });
  return file;
}
async function inspect() {
  const file = selectFile();
  fireEvent.click(screen.getByRole('button', { name: 'Preview CSV' }));
  await screen.findByRole('region', { name: 'CSV preview' });
  return file;
}

describe('Property CSV intake', () => {
  beforeEach(() => {
    vi.resetAllMocks(); auth.organizationId = 'org-1'; auth.role = 'editor'; auth.isDemo = false;
    vi.mocked(propertyIntakeApi.list).mockResolvedValue(list([]));
    vi.mocked(propertyIntakeApi.preview).mockResolvedValue(preview);
    vi.mocked(propertyIntakeApi.commit).mockResolvedValue({ ...preview, imported: 1 });
  });
  afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

  it('previews mixed rows without saving and imports only against the exact preview', async () => {
    mount();
    const file = await inspect();
    expect(propertyIntakeApi.preview).toHaveBeenCalledWith(file);
    expect(propertyIntakeApi.commit).not.toHaveBeenCalled();
    expect(screen.getByText('No research properties saved yet. Preview your CSV to get started.')).toBeInTheDocument();
    const result = screen.getByRole('region', { name: 'CSV preview' });
    expect(within(result).getByText('Row 5')).toBeInTheDocument();
    expect(within(result).getByText('State is required.')).toBeInTheDocument();
    expect(within(result).getByText('Owner differs from saved record.')).toBeInTheDocument();
    vi.mocked(propertyIntakeApi.list).mockResolvedValue(list([property]));
    fireEvent.click(screen.getByRole('button', { name: 'Import 1 new properties' }));
    await screen.findByText('Imported 1 new properties. Existing properties were not changed.');
    expect(propertyIntakeApi.commit).toHaveBeenCalledWith(file, 'snapshot-digest');
    expect(screen.getByRole('button', { name: 'Import 1 new properties' })).toBeDisabled();
    expect(within(result).getByText('State is required.')).toBeInTheDocument();
    expect(await screen.findByText('Showing 1–1 saved research properties.')).toBeInTheDocument();
  });

  it('clears a previous preview when a different file is selected', async () => {
    mount(); await inspect(); selectFile('replacement.csv');
    expect(screen.queryByRole('region', { name: 'CSV preview' })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Import 0 new properties' })).toBeDisabled();
    expect(propertyIntakeApi.commit).not.toHaveBeenCalled();
  });

  it('retires a busy import when a file changes and ignores its late response', async () => {
    let resolve!: (value: IntakePreview & { imported: number }) => void;
    vi.mocked(propertyIntakeApi.commit).mockReturnValueOnce(new Promise(done => { resolve = done; }));
    mount(); await inspect();
    fireEvent.click(screen.getByRole('button', { name: 'Import 1 new properties' }));
    expect(screen.getByLabelText('Property CSV')).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Importing…' })).toBeDisabled();
    // Programmatic changes can bypass a disabled native input. The replacement
    // still must retire the old busy state and preserve the next operation.
    const replacement = selectFile('replacement.csv');
    expect(screen.getByLabelText('Property CSV')).toBeEnabled();
    expect(screen.getByRole('button', { name: 'Preview CSV' })).toBeEnabled();
    vi.mocked(propertyIntakeApi.preview).mockResolvedValueOnce({ ...preview, preview_fingerprint: 'replacement-binding' });
    fireEvent.click(screen.getByRole('button', { name: 'Preview CSV' }));
    await screen.findByRole('region', { name: 'CSV preview' });
    expect(propertyIntakeApi.preview).toHaveBeenLastCalledWith(replacement);
    await act(async () => { resolve({ ...preview, imported: 1 }); });
    expect(screen.queryByText(/Imported 1 new properties/)).not.toBeInTheDocument();
    expect(screen.getByText('Selected: replacement.csv')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Import 1 new properties' })).toBeEnabled();
    expect(screen.getByLabelText('Property CSV')).toBeEnabled();
  });

  it('requires a new preview after a stale commit without losing the selected file', async () => {
    vi.mocked(propertyIntakeApi.commit).mockRejectedValueOnce(new ApiError('Stale preview', 409));
    mount(); await inspect(); fireEvent.click(screen.getByRole('button', { name: 'Import 1 new properties' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Preview the same file again');
    expect(screen.getByText('Selected: properties.csv')).toBeInTheDocument();
    expect(screen.queryByText(/Imported 1 new properties/)).not.toBeInTheDocument();
    expect(screen.queryByRole('region', { name: 'CSV preview' })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Import 0 new properties' })).toBeDisabled();
  });

  it('retains a failed preview file and reports the server error', async () => {
    vi.mocked(propertyIntakeApi.preview).mockRejectedValueOnce(new ApiError('CSV must have an address header.', 422));
    mount(); selectFile(); fireEvent.click(screen.getByRole('button', { name: 'Preview CSV' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('CSV must have an address header.');
    expect(screen.getByText('Selected: properties.csv')).toBeInTheDocument();
    expect(propertyIntakeApi.commit).not.toHaveBeenCalled();
  });

  it('lets a viewer preview but never enables import', async () => {
    auth.role = 'viewer'; mount(); await inspect();
    expect(screen.getByRole('button', { name: 'Import 1 new properties' })).toBeDisabled();
    expect(screen.getByText(/ask an administrator for editor access/)).toBeInTheDocument();
    expect(propertyIntakeApi.commit).not.toHaveBeenCalled();
  });

  it('does not call intake APIs or show file controls in the public demo', () => {
    auth.isDemo = true; mount();
    expect(screen.getByText(/The public demo is read-only/)).toBeInTheDocument();
    expect(screen.queryByLabelText('Property CSV')).not.toBeInTheDocument();
    expect(propertyIntakeApi.list).not.toHaveBeenCalled();
  });

  it('discards a pending preview after a workspace change', async () => {
    let resolve!: (value: IntakePreview) => void;
    vi.mocked(propertyIntakeApi.preview).mockReturnValueOnce(new Promise(done => { resolve = done; }));
    const view = mount(); selectFile(); fireEvent.click(screen.getByRole('button', { name: 'Preview CSV' }));
    auth.organizationId = 'org-2'; view.rerender(<PropertyIntake />);
    await act(async () => { resolve(preview); });
    expect(screen.queryByRole('region', { name: 'CSV preview' })).not.toBeInTheDocument();
    expect(screen.queryByText('Selected: properties.csv')).not.toBeInTheDocument();
  });

  it('keeps missing sources unknown and displays references as inert text', async () => {
    vi.mocked(propertyIntakeApi.list).mockResolvedValue(list([{ ...property, source_reference: 'javascript:alert(1)' }]));
    mount(); const saved = await screen.findByRole('region', { name: 'Saved research properties' });
    await waitFor(() => expect(within(saved).getByText('100 Synthetic Street')).toBeInTheDocument());
    expect(within(saved).getByText(/Source: Not provided/)).toBeInTheDocument();
    expect(within(saved).getByText(/javascript:alert\(1\)/)).toBeInTheDocument();
    expect(within(saved).queryByRole('link', { name: /javascript:alert/ })).not.toBeInTheDocument();
    expect(within(saved).getByRole('link', { name: 'View evidence' })).toHaveAttribute('href', '/property-evidence/p-1');
    expect(within(saved).getByText('Unreviewed · Not independently verified')).toBeInTheDocument();
  });

  it('paginates the saved list and discloses the exported page and omissions', async () => {
    vi.mocked(propertyIntakeApi.list)
      .mockResolvedValueOnce({ ...list([property]), has_more: true, next_offset: 100 })
      .mockResolvedValueOnce({ ...list([property]), offset: 100 });
    vi.mocked(propertyIntakeApi.export).mockResolvedValue({ blob: new Blob(['csv']), filename: 'properties.csv', exportedCount: 1, omittedCount: 100 });
    const BaseURL = URL;
    vi.stubGlobal('URL', class extends BaseURL {
      static createObjectURL = vi.fn(() => 'blob:synthetic');
      static revokeObjectURL = vi.fn();
    });
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined);
    mount();
    await screen.findByText('Showing 1–1 saved research properties; more properties available.');
    fireEvent.click(screen.getByRole('button', { name: 'Next properties' }));
    await screen.findByText('Showing 101–101 saved research properties.');
    expect(propertyIntakeApi.list).toHaveBeenCalledWith(100);
    fireEvent.click(screen.getByRole('button', { name: 'Export properties CSV' }));
    expect(await screen.findByText(/Exported current page: 1 properties\. 100 properties outside this page were excluded/)).toBeInTheDocument();
    expect(propertyIntakeApi.export).toHaveBeenCalledWith(100);
    expect(click).toHaveBeenCalledOnce();
    expect(screen.getByRole('button', { name: 'Next properties' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Previous properties' })).toBeEnabled();
  });
});
