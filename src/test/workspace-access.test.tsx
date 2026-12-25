import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { WorkspaceAccess } from '@/components/WorkspaceAccess';
import { authApi } from '@/api/auth';

const auth = vi.hoisted(() => ({ user: { id: 'u1' }, organizationId: 'private', role: 'admin', isDemo: false, switchOrganization: vi.fn() }));
vi.mock('@/contexts/AuthContext', () => ({ useAuth: () => auth }));
vi.mock('@/api/auth', () => ({ authApi: { myOrganizations: vi.fn() } }));
const item = (id: string, role: string) => ({ organization: { id, name: id === 'private' ? 'Private firm' : 'Shared firm' }, role });
function mount() {
  return render(<MemoryRouter><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><WorkspaceAccess /></QueryClientProvider></MemoryRouter>);
}

describe('Workspace access', () => {
  beforeEach(() => { vi.resetAllMocks(); auth.isDemo = false; auth.role = 'admin'; vi.mocked(authApi.myOrganizations).mockResolvedValue([item('private', 'admin'), item('shared', 'editor')] as never); });
  afterEach(cleanup);
  it('explains private access and switches only a selected membership', async () => {
    mount();
    expect(screen.getByText(/No invitation email is sent/)).toBeInTheDocument();
    const select = await screen.findByRole('combobox', { name: 'Workspace' });
    expect(select).toHaveValue('private');
    expect(screen.getByRole('button', { name: 'Switch workspace' })).toBeDisabled();
    fireEvent.change(select, { target: { value: 'shared' } });
    fireEvent.click(screen.getByRole('button', { name: 'Switch workspace' }));
    await waitFor(() => expect(auth.switchOrganization).toHaveBeenCalledWith('shared'));
    expect(screen.getByRole('link', { name: 'Manage team' })).toHaveAttribute('href', '/team');
  });
  it('offers viewers the workspace selector without claiming editor access', async () => {
    auth.role = 'viewer'; mount();
    expect(await screen.findByText(/Your access: viewer/)).toBeInTheDocument();
    expect(await screen.findByRole('combobox', { name: 'Workspace' })).toBeInTheDocument();
  });
  it('does not fetch or expose workspace controls in the public demo', () => {
    auth.isDemo = true; mount();
    expect(authApi.myOrganizations).not.toHaveBeenCalled();
    expect(screen.queryByText('Workspace access')).not.toBeInTheDocument();
  });
  it('shows fetch failures with an explicit retry rather than an empty membership list', async () => {
    vi.mocked(authApi.myOrganizations).mockRejectedValueOnce(new Error('offline'));
    mount();
    expect(await screen.findByRole('alert')).toHaveTextContent('Could not load your workspaces');
    expect(screen.getByRole('button', { name: 'Retry workspaces' })).toBeInTheDocument();
    expect(auth.switchOrganization).not.toHaveBeenCalled();
  });
  it('reports a failed switch without claiming success', async () => {
    auth.switchOrganization.mockRejectedValueOnce(new Error('denied'));
    mount();
    fireEvent.change(await screen.findByRole('combobox', { name: 'Workspace' }), { target: { value: 'shared' } });
    fireEvent.click(screen.getByRole('button', { name: 'Switch workspace' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Could not switch workspace');
  });
});
