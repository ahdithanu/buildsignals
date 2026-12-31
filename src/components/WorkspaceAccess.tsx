import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { authApi } from '@/api/auth';
import { useAuth } from '@/contexts/AuthContext';

export function WorkspaceAccess() {
  const { organizationId, user, role, isDemo, switchOrganization } = useAuth();
  const [selected, setSelected] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const organizations = useQuery({
    queryKey: ['my-workspaces', user?.id, organizationId, role],
    queryFn: authApi.myOrganizations,
    enabled: !!user && !isDemo,
  });
  if (isDemo || !user) return null;
  async function switchWorkspace() {
    setError(null);
    setPending(true);
    try { await switchOrganization(selected); }
    catch { setError('Could not switch workspace. Sign in again and retry.'); }
    finally { setPending(false); }
  }
  return <section aria-labelledby="workspace-access-heading" className="mb-6 rounded-xl border bg-card p-5 space-y-3">
    <h3 id="workspace-access-heading" className="font-semibold">Workspace access</h3>
    <p className="text-sm">Your private workspace is separate from the public read-only demo. Your access: {role ?? 'unavailable'}.</p>
    <p className="text-sm">A teammate must register first. An administrator can then add them to the shared workspace from Team. No invitation email is sent.</p>
    {organizations.isLoading ? <p role="status">Loading workspaces…</p> : organizations.isError ?
      <div><p role="alert">Could not load your workspaces.</p><button onClick={() => void organizations.refetch()}>Retry workspaces</button></div> :
      <form className="flex flex-wrap items-end gap-3" onSubmit={event => { event.preventDefault(); void switchWorkspace(); }}>
        <label className="flex flex-col gap-1 text-sm">Workspace
          <select value={selected || organizationId || ''} onChange={event => setSelected(event.target.value)} className="border rounded p-2 bg-background max-w-full" disabled={pending}>
            {(organizations.data ?? []).map(item => <option key={item.organization.id} value={item.organization.id}>
              {item.organization.name} ({item.role}){item.organization.id === organizationId ? ' — current' : ''}
            </option>)}
          </select>
        </label>
        <button className="border rounded px-3 py-2 text-sm disabled:opacity-50" disabled={pending || !selected || selected === organizationId}>
          {pending ? 'Switching workspace…' : 'Switch workspace'}
        </button>
      </form>}
    {error && <p role="alert">{error}</p>}
    <Link className="inline-block text-sm underline" to="/team">Manage team</Link>
  </section>;
}
