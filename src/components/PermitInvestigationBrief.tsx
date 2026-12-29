import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { useAuth } from '@/contexts/AuthContext';
import { investigationBriefApi } from '@/api/investigationBrief';
import { briefMarkdown } from '@/lib/investigationBriefMarkdown';
import { safeSourceUrl } from '@/lib/sourceUrl';
import { Button } from '@/components/ui/button';
export function PermitInvestigationBrief({ permitId }: {
    permitId: string;
}) {
    const { organizationId, isAuthenticated } = useAuth();
    return <Brief key={`${organizationId}:${permitId}`} permitId={permitId} organizationId={organizationId} enabled={Boolean(isAuthenticated && organizationId)}/>;
}
function Brief({ permitId, organizationId, enabled }: {
    permitId: string;
    organizationId: string | null;
    enabled: boolean;
}) {
    const [requested, setRequested] = useState(false);
    const query = useQuery({ queryKey: ['investigation-brief', organizationId, permitId], queryFn: () => investigationBriefApi.get(permitId), enabled: enabled && requested, retry: false, staleTime: 0 });
    const b = enabled && requested && !query.error && !query.isFetching && query.data?.permit_id === permitId ? query.data : undefined;
    function download() {
        if (!b || !enabled)
            return;
        const url = URL.createObjectURL(new Blob([briefMarkdown(b)], { type: 'text/markdown;charset=utf-8' }));
        const a = document.createElement('a');
        a.href = url;
        a.download = 'investigation-brief.md';
        a.click();
        URL.revokeObjectURL(url);
    }
    return <section id="investigation-brief" aria-label="Investigation brief" className="min-w-0 rounded-md border bg-card p-4 space-y-4">
    <h3 className="text-sm font-semibold">Investigation brief</h3>
    <p className="text-sm text-muted-foreground">Review recorded evidence, research hypotheses and what to verify next. Investment merit is not assessed.</p>
    <Button disabled={!enabled || query.isFetching} variant="outline" onClick={() => { if (requested)
        void query.refetch();
    else
        setRequested(true); }}>{requested ? 'Refresh investigation brief' : 'Build investigation brief'}</Button>
    {requested && query.isFetching && <p role="status">Building investigation brief...</p>}
    {requested && query.error && <p role="alert">Investigation brief could not be loaded. <button className="underline" onClick={() => void query.refetch()}>Retry brief</button>
        </p>}
    {b && <>
        <h4 className="font-semibold break-words">Filing {b.reference}</h4>{b.location && <p className="text-sm">{b.location}</p>}<p className="text-xs">Generated: {new Date(b.generated_at).toLocaleString()}</p>
        <h4 className="font-semibold">Observed facts</h4>
        <dl className="grid gap-3 sm:grid-cols-2">{b.facts.map((f, i) => <div key={i}>
            <dt className="text-xs text-muted-foreground">{f.label}</dt>
            <dd className="text-sm break-words">{f.value}</dd>
            </div>)}</dl>
      <h4 className="font-semibold">Source version differences</h4>
        <p className="text-sm">{b.observation.summary}</p>
        <p className="text-xs">Changed fields: {b.observation.changed_fields.join(', ') || 'None reported'}{b.observation.other_fields_changed ? '; other source fields changed' : ''}</p>
      <h4 className="font-semibold">Company identity</h4>{!b.companies.length && <p>No company matches supplied.</p>}{b.companies.map(c => <p key={c.id} className="text-sm break-words">{c.name} · {c.review_status} · {Math.round(c.confidence * 100)}% company-match confidence{c.needs_reverification && ' · Reverification needed'}</p>)}
      <h4 className="font-semibold">Related entities</h4>{!b.related_entities.length && <p>No supported related entities supplied.</p>}{b.related_entities.map(e => <p key={`${e.id}:${e.relationship_type}`} className="text-sm">
            <Link className="underline" to={`/graph/entities/${encodeURIComponent(e.id)}`}>{e.name}</Link> · {e.relationship_type} · {e.is_current ? 'Current relationship' : 'Historical relationship'}</p>)}
      <h4 className="font-semibold">Research hypotheses — unassessed</h4>{b.hypotheses.map((h, i) => <div key={i} className="text-sm">
            <p>{h.statement}</p>
            <p className="text-muted-foreground">Basis: {h.basis}</p>
            </div>)}
      <h4 className="font-semibold">Counterevidence</h4>{b.counterevidence.length ? b.counterevidence.map((c, i) => <p key={i}>{c.statement}</p>) : <p className="text-sm">No counterevidence supplied; this does not establish its absence.</p>}
      <h4 className="font-semibold">Unknowns</h4>
        <ul className="list-disc pl-5 text-sm">{b.unknowns.map((v, i) => <li key={i}>{v}</li>)}</ul>
        <h4 className="font-semibold">Verification steps</h4>
        <ol className="list-decimal pl-5 text-sm">{b.next_steps.map((v, i) => <li key={i}>{v}</li>)}</ol>
      <h4 className="font-semibold">Sources</h4>{b.sources.map(s => <div key={s.evidence_id} className="text-xs break-words">{safeSourceUrl(s.url) ? <a className="underline" href={safeSourceUrl(s.url)} target="_blank" rel="noopener noreferrer">{s.source_name}</a> : s.source_name}<p>Observed: {s.observed_at || 'Unknown'}</p>
            <p>Evidence: {s.evidence_id}</p>
            </div>)}
      {Object.values(b.limits).some(Boolean) && <p role="status" className="text-sm">Scope limited: some evidence is unavailable or results are truncated.</p>}<details className="text-xs break-all">
        <summary>Evidence binding</summary>
        <p>Fingerprint: {b.evidence_fingerprint}</p>
        <p>Generated at: {b.generated_at}</p>
        <p>Current raw: {b.observation.current_raw_id || 'Unavailable'}</p>
        <p>Previous raw: {b.observation.previous_raw_id || 'Unavailable'}</p>
        <p>Observed at: {b.observation.observed_at || 'Unknown'}</p>
        <p>Source updated at: {b.observation.source_updated_at || 'Unknown'}</p>
        <p>Other source fields changed: {b.observation.other_fields_changed ? 'Yes' : 'No'}</p>
        {Object.entries(b.limits).filter(([, limited]) => limited).map(([name]) => <p key={name}>Scope limit: {name.replace(/_/g, ' ')}</p>)}
      </details>
        <Button onClick={download} variant="outline">Download brief Markdown</Button>
    </>}
  </section>;
}
