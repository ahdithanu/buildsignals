import type { ReactNode } from 'react';
import { MemoryRouter } from 'react-router-dom';
import { authApi } from '@/api/auth';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import Settings from '@/pages/Settings';
import {
  organizationsApi,
  type ApiKeyCreateResponse,
  type ApiKeyResponse,
  type ApiKeyUsageSummary,
} from '@/api/organizations';

const auth = vi.hoisted(() => ({
  organizationId: 'org-a',
  role: 'admin',
  user: { id: 'admin-a' },
  isLoading: false,
  isAuthenticated: true,
}));

vi.mock('@/contexts/AuthContext', () => ({ useAuth: () => auth }));
vi.mock('@/components/Layout', () => ({ Layout: ({ children }: { children: ReactNode }) => <main>{children}</main> }));
vi.mock('@/hooks/use-toast', () => ({ useToast: () => ({ toast: vi.fn() }) }));

const key: ApiKeyResponse = {
  id: 'key-1',
  name: 'Warehouse export',
  key_prefix: 'test-key-prefix',
  scopes: ['read'],
  created_by: 'admin-a',
  created_at: '2026-09-28T10:00:00Z',
  revoked_at: null,
  revoked_by: null,
  last_used_at: null,
  expires_at: '2026-12-27T23:59:59Z',
  rotation_due: false,
  usage_total_calls: 12,
  usage_last_called_at: '2026-09-28T10:05:00Z',
  rate_limit_limit: 120,
  rate_limit_window_seconds: 60,
};

const created: ApiKeyCreateResponse = {
  ...key,
  id: 'key-2',
  key_prefix: 'new-test-key-prefix',
  secret: 'one-time-test-secret',
};

const usage: ApiKeyUsageSummary = {
  api_key_id: 'key-1',
  total_calls: 12,
  total_items: 18,
  last_called_at: '2026-09-28T10:05:00Z',
  endpoints: [
    {
      path: '/public/deals',
      method: 'GET',
      total_calls: 12,
      total_items: 18,
      last_called_at: '2026-09-28T10:05:00Z',
    },
  ],
  daily: [
    {
      usage_date: '2026-09-28',
      total_calls: 12,
      total_items: 18,
      average_latency_ms: 42,
      last_status_code: 200,
    },
  ],
};

let client: QueryClient;

function mount() {
  client = new QueryClient({
    defaultOptions: { queries: { retry: false, staleTime: Infinity }, mutations: { retry: false } },
  });
  return render(
    <MemoryRouter><QueryClientProvider client={client}>
      <Settings />
    </QueryClientProvider></MemoryRouter>,
  );
}

beforeEach(() => {
  vi.spyOn(authApi, 'myOrganizations').mockResolvedValue([]);
  Object.assign(auth, { organizationId: 'org-a', role: 'admin' });
  vi.spyOn(organizationsApi, 'listApiKeys').mockResolvedValue([key]);
  vi.spyOn(organizationsApi, 'createApiKey').mockResolvedValue(created);
  vi.spyOn(organizationsApi, 'revokeApiKey').mockResolvedValue({ ...key, revoked_at: '2026-09-28T10:10:00Z' });
  vi.spyOn(organizationsApi, 'getApiKeyUsage').mockResolvedValue(usage);
  vi.spyOn(organizationsApi, 'rebuildApiKeyUsageRollups').mockResolvedValue({
    api_key_id: 'key-1',
    rebuilt_events: 12,
  });
  vi.spyOn(organizationsApi, 'listWebhookSubscriptions').mockResolvedValue([]);
  vi.spyOn(organizationsApi, 'getWebhookDeliverySummary').mockResolvedValue({
    organization_id: 'org-a',
    total: 4,
    pending: 2,
    delivered: 2,
    failed: 0,
    dead_lettered: 0,
    subscriptions_active: 1,
    subscriptions_disabled: 0,
    failure_rate: 0,
    latest_attempted_at: null,
    latest_created_at: '2026-09-28T10:05:00Z',
    last_error_message: null,
  });
  vi.spyOn(organizationsApi, 'getWebhookQueueSnapshot').mockResolvedValue({
    organization_id: 'org-a',
    pending: 2,
    due_now: 1,
    scheduled: 1,
    exhausted: 0,
    active_leases: 1,
    max_attempts: 6,
    next_due_at: '2026-09-28T10:10:00Z',
    oldest_due_at: '2026-09-28T10:00:00Z',
  });
  vi.spyOn(organizationsApi, 'listWebhookDeadLetters').mockResolvedValue([]);
  vi.spyOn(organizationsApi, 'listWebhookDeliveries').mockResolvedValue([]);
});

afterEach(() => {
  cleanup();
  client?.clear();
  vi.restoreAllMocks();
});

describe('Settings API keys', () => {
  it('hides API key management from non-admins', () => {
    auth.role = 'viewer';
    mount();
    expect(screen.queryByText('Organization API keys')).not.toBeInTheDocument();
    expect(organizationsApi.listApiKeys).not.toHaveBeenCalled();
  });

  it('lists keys and creates a one-time secret for admins', async () => {
    mount();
    expect(await screen.findByText('Organization API keys')).toBeInTheDocument();
    expect(await screen.findByText('test-key-prefix')).toBeInTheDocument();
    expect(screen.getByText('Workers are actively processing claimed deliveries.')).toBeInTheDocument();
    expect(await screen.findByText('In flight')).toBeInTheDocument();
    expect(screen.getByText('Claimed by workers')).toBeInTheDocument();
    expect(await screen.findByText(/Usage: 12 calls/)).toBeInTheDocument();
    expect(screen.getByText(/Limit 120\/60s/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'View usage' }));
    expect(await screen.findByText('Daily usage rollups')).toBeInTheDocument();
    expect(await screen.findByText('12 calls')).toBeInTheDocument();
    expect(screen.getByText(/18 items/)).toBeInTheDocument();
    expect(screen.getByText('Last status 200')).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText('Key name'), { target: { value: 'Partner export' } });
    fireEvent.click(screen.getByRole('button', { name: 'write' }));
    fireEvent.click(screen.getByRole('button', { name: 'Create key' }));

    await waitFor(() => expect(organizationsApi.createApiKey).toHaveBeenCalledWith('org-a', {
      name: 'Partner export',
      scopes: ['read', 'write'],
      expires_at: expect.stringMatching(/^20\d\d-\d\d-\d\dT23:59:59\.000Z$/),
    }));
    expect(await screen.findByText('One-time secret')).toBeInTheDocument();
    expect(screen.getByText('one-time-test-secret')).toBeInTheDocument();
    expect(screen.getByText('Verify integration health')).toBeInTheDocument();
    expect(screen.getByText(/curl -sS "http:\/\/localhost:3000\/v1\/public\/me"/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Copy health check' })).toBeInTheDocument();
  });
});
