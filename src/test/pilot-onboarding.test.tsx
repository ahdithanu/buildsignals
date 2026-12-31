import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import PilotOnboarding from '@/pages/PilotOnboarding';
import { authApi } from '@/api/auth';
import { apiClient } from '@/api/client';
import { propertyBuyBoxApi, type PropertyBuyBox } from '@/api/propertyBuyBox';
import type { MyOrganizationItem } from '@/types/auth';
const auth = vi.hoisted(() => ({ user: { id: 'user-1' }, organizationId: 'org-1', role: 'admin', isDemo: false, isLoading: false }));
vi.mock('@/contexts/AuthContext', () => ({ useAuth: () => auth }));
vi.mock('@/components/Layout', () => ({ Layout: ({ children }: { children: React.ReactNode }) => <main>{children}</main> }));
vi.mock('@/api/auth', () => ({ authApi: { myOrganizations: vi.fn() } }));
vi.mock('@/api/client', () => ({ apiClient: { get: vi.fn() } }));
vi.mock('@/api/propertyBuyBox', () => ({ propertyBuyBoxApi: { get: vi.fn() } }));
const box: PropertyBuyBox = { id: 'box-1', name: 'Ohio buying criteria', state: 'OH', county: 'Franklin', min_units: 20, max_units: 100, version: 1, created_at: '2026-12-30', updated_at: '2026-12-30' };
let savedBox: PropertyBuyBox | null;
let properties: boolean;
let reviewed: boolean;
function workspace(id = auth.organizationId): MyOrganizationItem[] {
  return [{ organization: { id, name: `Workspace ${id}`, slug: id, is_active: true, created_at: '2026-12-30' }, role: 'admin', is_default: true, joined_at: '2026-12-30' }];
}
function mount(client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } })) {
  const wrapper = ({ children }: { children: React.ReactNode }) => <MemoryRouter><QueryClientProvider client={client}>{children}</QueryClientProvider></MemoryRouter>;
  return render(<PilotOnboarding />, { wrapper });
}
function step(number: number, title: string) { return screen.getByRole('button', { name: `Step ${number}: ${title}` }); }
async function ready() { return screen.findByRole('navigation', { name: 'Onboarding progress' }); }

describe('Guided pilot onboarding', () => {
  beforeEach(() => {
    vi.resetAllMocks(); auth.user.id = 'user-1'; auth.organizationId = 'org-1'; auth.role = 'admin'; auth.isDemo = false; auth.isLoading = false;
    savedBox = null; properties = false; reviewed = false;
    vi.mocked(authApi.myOrganizations).mockImplementation(async () => workspace());
    vi.mocked(propertyBuyBoxApi.get).mockImplementation(async () => ({ buy_box: savedBox }));
    vi.mocked(apiClient.get).mockImplementation(async (_path, params) => ({ items: (params?.status === 'all' ? properties : params?.status === 'follow_up' && reviewed) ? [{}] : [], has_more: false, limit: 1, offset: 0, next_offset: null }));
  });
  afterEach(() => { cleanup(); vi.restoreAllMocks(); });

  it('starts after the already-created workspace and reads only bounded server facts', async () => {
    mount(); await ready();
    expect(step(2, 'Set buying criteria')).toHaveAttribute('aria-current', 'step');
    expect(step(1, 'Create workspace')).toHaveTextContent('Complete');
    expect(screen.getByRole('link', { name: 'Set buying criteria' })).toHaveAttribute('href', '/property-buy-box');
    expect(apiClient.get).toHaveBeenCalledTimes(4);
    for (const [, params] of vi.mocked(apiClient.get).mock.calls) expect(params).toMatchObject({ limit: 1, offset: 0 });
    expect(localStorage.length).toBe(0);
    fireEvent.click(step(1, 'Create workspace'));
    expect(screen.getByText('Workspace org-1')).toBeInTheDocument();
    expect(screen.getByText('You are signed in to this workspace. Your account is ready to start property research.')).toBeInTheDocument();
    expect(screen.queryByRole('textbox')).not.toBeInTheDocument();
  });

  it('resumes from saved criteria and properties and recognises a follow-up review', async () => {
    savedBox = box; properties = true; reviewed = true;
    mount(); await ready();
    expect(step(4, 'Review your first property')).toHaveAttribute('aria-current', 'step');
    expect(screen.getByRole('status')).toHaveTextContent('Your first property review is saved');
    expect(screen.getByRole('link', { name: 'Review properties' })).toHaveAttribute('href', '/review-properties');
    expect(step(2, 'Set buying criteria')).toHaveTextContent('Complete');
  });

  it('refreshes current server progress and moves keyboard focus on next and back', async () => {
    savedBox = box;
    mount(); await ready();
    expect(step(3, 'Import properties')).toHaveAttribute('aria-current', 'step');
    expect(screen.getByRole('link', { name: 'Import property CSV' })).toHaveAttribute('href', '/property-intake');
    properties = true;
    fireEvent.click(screen.getByRole('button', { name: 'Refresh saved progress' }));
    await screen.findByRole('link', { name: 'Review properties' });
    expect(step(4, 'Review your first property')).toHaveAttribute('aria-current', 'step');
    fireEvent.click(screen.getByRole('button', { name: /^Back$/ }));
    await waitFor(() => expect(screen.getByRole('heading', { name: 'Import properties' })).toHaveFocus());
    expect(step(3, 'Import properties')).toHaveTextContent('Complete');
    fireEvent.click(screen.getByRole('button', { name: 'Continue to property review' }));
    await waitFor(() => expect(screen.getByRole('heading', { name: 'Review your first property' })).toHaveFocus());
  });

  it('does not present partial successes as completed setup and explicitly retries', async () => {
    savedBox = box; properties = true;
    vi.mocked(apiClient.get).mockRejectedValueOnce(new Error('Unavailable'));
    mount(); await screen.findByRole('alert');
    expect(screen.queryByRole('navigation', { name: 'Onboarding progress' })).not.toBeInTheDocument();
    expect(screen.getByRole('alert')).toHaveTextContent('No completion is assumed');
    fireEvent.click(screen.getByRole('button', { name: 'Retry setup' })); await ready();
    expect(step(4, 'Review your first property')).toHaveAttribute('aria-current', 'step');
    expect(step(3, 'Import properties')).toHaveTextContent('Complete');
  });

  it('refuses a current workspace absent from membership observations', async () => {
    vi.mocked(authApi.myOrganizations).mockResolvedValue(workspace('not-current'));
    mount(); await screen.findByRole('alert');
    expect(screen.queryByRole('navigation', { name: 'Onboarding progress' })).not.toBeInTheDocument();
  });

  it('does not query or offer private writes to a public demo session', async () => {
    auth.isDemo = true; mount();
    expect(screen.getByText('The public demo is read-only. Sign in or create an account to save criteria and review your own property list.')).toBeInTheDocument();
    expect(authApi.myOrganizations).not.toHaveBeenCalled(); expect(apiClient.get).not.toHaveBeenCalled();
    expect(propertyBuyBoxApi.get).not.toHaveBeenCalled();
  });

  it('gives viewers a read-only explanation instead of write tasks', async () => {
    auth.role = 'viewer'; mount();
    await screen.findByRole('heading', { name: 'You have read-only access' });
    expect(screen.getByRole('link', { name: 'Review properties' })).toHaveAttribute('href', '/review-properties');
    expect(screen.queryByRole('link', { name: 'Set buying criteria' })).not.toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'Import property CSV' })).not.toBeInTheDocument();
  });

  it('clears the selected step and private data when the workspace changes', async () => {
    savedBox = box; properties = true;
    const view = mount(); await ready(); fireEvent.click(step(2, 'Set buying criteria'));
    expect(screen.getByText('Ohio buying criteria')).toBeInTheDocument();
    auth.organizationId = 'org-2'; savedBox = null; properties = false;
    view.rerender(<PilotOnboarding />); await ready();
    await waitFor(() => expect(step(2, 'Set buying criteria')).toHaveAttribute('aria-current', 'step'));
    expect(screen.queryByText('Ohio buying criteria')).not.toBeInTheDocument();
    fireEvent.click(step(1, 'Create workspace')); expect(screen.getByText('Workspace org-2')).toBeInTheDocument();
  });

  it('ignores a late setup response from the previous workspace', async () => {
    let resolve!: (value: { buy_box: PropertyBuyBox | null }) => void;
    vi.mocked(propertyBuyBoxApi.get).mockReturnValueOnce(new Promise(done => { resolve = done; })).mockResolvedValue({ buy_box: null });
    const view = mount(); expect(screen.getByRole('status')).toHaveTextContent('Loading your saved setup');
    auth.organizationId = 'org-2';
    view.rerender(<PilotOnboarding />); await ready();
    await act(async () => resolve({ buy_box: box }));
    expect(screen.queryByText('Ohio buying criteria')).not.toBeInTheDocument();
    expect(step(2, 'Set buying criteria')).toHaveAttribute('aria-current', 'step');
    fireEvent.click(step(1, 'Create workspace')); expect(screen.getByText('Workspace org-2')).toBeInTheDocument();
  });
  it('hides cached completion until a fresh remount confirms current server facts', async () => {
    savedBox = box; properties = true; reviewed = true;
    const client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: Infinity } } });
    const first = mount(client); await ready();
    expect(step(4, 'Review your first property')).toHaveTextContent('Complete');
    first.unmount();
    let resolve!: (value: { buy_box: PropertyBuyBox | null }) => void;
    savedBox = null; properties = false; reviewed = false;
    vi.mocked(propertyBuyBoxApi.get).mockReturnValueOnce(new Promise(done => { resolve = done; }));
    mount(client);
    expect(screen.getByRole('status')).toHaveTextContent('Loading your saved setup');
    expect(screen.queryByRole('navigation', { name: 'Onboarding progress' })).not.toBeInTheDocument();
    await act(async () => resolve({ buy_box: null })); await ready();
    expect(step(2, 'Set buying criteria')).toHaveAttribute('aria-current', 'step');
    expect(step(3, 'Import properties')).toHaveTextContent('To do');
    client.clear();
  });

  it('retires prior completion after a failed refresh rather than showing cached success', async () => {
    savedBox = box; properties = true; reviewed = true;
    mount(); await ready();
    vi.mocked(propertyBuyBoxApi.get).mockRejectedValueOnce(new Error('Cannot confirm'));
    fireEvent.click(screen.getByRole('button', { name: 'Refresh saved progress' }));
    await screen.findByRole('alert');
    expect(screen.queryByRole('navigation', { name: 'Onboarding progress' })).not.toBeInTheDocument();
    expect(screen.queryByText('Your first property review is saved. You can keep reviewing your list.')).not.toBeInTheDocument();
  });

  it('does not share cached progress with a different user in the same organization', async () => {
    savedBox = box; properties = true;
    const view = mount(); await ready(); fireEvent.click(step(2, 'Set buying criteria'));
    expect(screen.getByText('Ohio buying criteria')).toBeInTheDocument();
    auth.user.id = 'user-2'; savedBox = null; properties = false;
    view.rerender(<PilotOnboarding />); await ready();
    expect(screen.queryByText('Ohio buying criteria')).not.toBeInTheDocument();
    expect(step(2, 'Set buying criteria')).toHaveAttribute('aria-current', 'step');
  });

});
