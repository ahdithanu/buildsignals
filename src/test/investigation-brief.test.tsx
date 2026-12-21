import { briefMarkdown } from '@/lib/investigationBriefMarkdown';
import { fireEvent, render, screen } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { PermitInvestigationBrief } from '@/components/PermitInvestigationBrief';
import { investigationBriefApi, type InvestigationBrief } from '@/api/investigationBrief';
vi.mock('@/api/investigationBrief', () => ({ investigationBriefApi: { get: vi.fn() } }));
const identity = { organizationId: 'org', isAuthenticated: true };
vi.mock('@/contexts/AuthContext', () => ({ useAuth: () => identity }));
const brief: InvestigationBrief = {
    schema_version: '1', permit_id: 'permit', generated_at: '2026-12-21', evidence_fingerprint: 'hash', title: 'Research', reference: 'REF', location: null, filing_status: 'In Review', approval_stage: 'pre_approval',
    observation: { kind: 'raw_changed', changed_fields: ['updated'], other_fields_changed: false, current_raw_id: 'raw', previous_raw_id: 'old', observed_at: null, source_updated_at: null, summary: 'Only updated changed; project progress is not established.' }, facts: [{ label: 'Status', value: 'In Review', evidence_id: 'raw' }], companies: [], related_entities: [], hypotheses: [{ statement: 'Investigate the site', basis: 'Recorded filing', confidence: 'unassessed' }], counterevidence: [], unknowns: ['Opening not established'], next_steps: ['Verify official stage'], sources: [{ evidence_id: 'raw', source_name: 'Unsafe source', url: 'javascript:alert(1)', observed_at: null, content_hash: 'hash' }], limits: { companies_truncated: false, related_entities_truncated: false, history_truncated: false, payload_unavailable: false },
};
function show() { return render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><PermitInvestigationBrief permitId="permit"/></MemoryRouter></QueryClientProvider>); }
describe('Investigation brief', () => {
    beforeEach(() => { vi.clearAllMocks(); identity.organizationId = 'org'; identity.isAuthenticated = true; });
    it('loads only on request and preserves research limitations', async () => {
        vi.mocked(investigationBriefApi.get).mockResolvedValue(brief);
        show();
        expect(investigationBriefApi.get).not.toHaveBeenCalled();
        fireEvent.click(screen.getByRole('button', { name: 'Build investigation brief' }));
        expect(await screen.findByText(brief.observation.summary)).toBeInTheDocument();
        expect(screen.getByText('No counterevidence supplied; this does not establish its absence.')).toBeInTheDocument();
        expect(screen.queryByRole('link', { name: 'Unsafe source' })).not.toBeInTheDocument();
        expect(screen.getByRole('button', { name: 'Download brief Markdown' })).toBeEnabled();
    });
    it('escapes markdown injection and excludes unsafe links', () => {
        const output = briefMarkdown({ ...brief, title: '<script>\n# bad [click](javascript:x)' });
        expect(output).not.toContain('<script>');
        expect(output).not.toContain('\n# bad');
        expect(output).not.toContain('javascript:alert');
        expect(output).toContain('Evidence fingerprint: hash');expect(output).toContain('Permit: permit');expect(output).toContain('Location: not recorded');expect(output).toContain('Stored filing status: In Review');
    });
});
it('hides prior data after authentication expires', async () => {
    vi.mocked(investigationBriefApi.get).mockResolvedValue(brief);
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const view = () => <QueryClientProvider client={client}><MemoryRouter><PermitInvestigationBrief permitId="permit"/></MemoryRouter></QueryClientProvider>;
    const result = render(view());
    fireEvent.click(screen.getByRole('button', { name: 'Build investigation brief' }));
    await screen.findByRole('button', { name: 'Download brief Markdown' });
    identity.isAuthenticated = false;
    result.rerender(view());
    expect(screen.queryByRole('button', { name: 'Download brief Markdown' })).not.toBeInTheDocument();
    identity.isAuthenticated = true;
});
it('hides export after a failed refresh', async () => {
    vi.mocked(investigationBriefApi.get).mockResolvedValueOnce(brief).mockRejectedValueOnce(new Error('offline'));
    show();
    fireEvent.click(screen.getByRole('button', { name: 'Build investigation brief' }));
    await screen.findByRole('button', { name: 'Download brief Markdown' });
    fireEvent.click(screen.getByRole('button', { name: 'Refresh investigation brief' }));
    await screen.findByRole('alert');
    expect(screen.queryByRole('button', { name: 'Download brief Markdown' })).not.toBeInTheDocument();
});
it('refuses data for a mismatched permit', async () => {
    vi.mocked(investigationBriefApi.get).mockResolvedValue({ ...brief, permit_id: 'other' });
    show();
    fireEvent.click(screen.getByRole('button', { name: 'Build investigation brief' }));
    await screen.findByRole('button', { name: 'Refresh investigation brief' });
    expect(screen.queryByRole('button', { name: 'Download brief Markdown' })).not.toBeInTheDocument();
});

it('remounts the brief on tenant and permit switches, including cached results', async () => {
    identity.organizationId = 'org'; identity.isAuthenticated = true;
    vi.mocked(investigationBriefApi.get).mockResolvedValue(brief);
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const view = (permitId: string) => <QueryClientProvider client={client}><MemoryRouter><PermitInvestigationBrief permitId={permitId} /></MemoryRouter></QueryClientProvider>;
    const result = render(view('permit'));
    fireEvent.click(screen.getByRole('button', { name: 'Build investigation brief' }));
    await screen.findByRole('button', { name: 'Download brief Markdown' });
    identity.organizationId = 'other-org'; result.rerender(view('permit'));
    expect(screen.queryByRole('button', { name: 'Download brief Markdown' })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Build investigation brief' })).toBeInTheDocument();
    identity.organizationId = 'org'; result.rerender(view('permit'));
    expect(screen.queryByRole('button', { name: 'Download brief Markdown' })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Build investigation brief' }));
    await screen.findByRole('button', { name: 'Download brief Markdown' });
    result.rerender(view('another-permit'));
    expect(screen.queryByRole('button', { name: 'Download brief Markdown' })).not.toBeInTheDocument();
    identity.organizationId = 'org';
});
