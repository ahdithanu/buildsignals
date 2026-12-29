import { useEffect, useRef, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { propertyReviewApi, type PropertyDecisionFormat } from '@/api/propertyReview';

const buttonClass = 'rounded border px-3 py-2 text-sm font-medium disabled:opacity-50 disabled:cursor-not-allowed';

export function PropertyDecisionHistory({ propertyId, scope, reviewVersion, onSelectCorrection }: {
  propertyId: string; scope: string; reviewVersion: number; onSelectCorrection?: (eventId: string) => void;
}) {
  const [opened, setOpened] = useState(false);
  const [offset, setOffset] = useState(0);
  const [exporting, setExporting] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const mounted = useRef(true);
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; }; }, []);
  const history = useQuery({
    queryKey: ['property-decision-history', scope, propertyId, reviewVersion, offset],
    queryFn: () => propertyReviewApi.history(propertyId, offset),
    enabled: opened, retry: false, refetchOnWindowFocus: false, refetchOnReconnect: false,
  });
  async function download(eventId: string, format: PropertyDecisionFormat) {
    if (exporting) return;
    setExporting(eventId); setError(null);
    try {
      const file = await propertyReviewApi.exportHistory(propertyId, eventId, format);
      if (!mounted.current) return;
      const url = URL.createObjectURL(file.blob);
      const anchor = document.createElement('a');
      anchor.href = url; anchor.download = file.filename || `property-decision-${eventId}.${format === 'json' ? 'json' : 'md'}`;
      anchor.click(); URL.revokeObjectURL(url);
    } catch (cause) {
      if (mounted.current) setError(cause instanceof Error ? cause.message : 'Could not export the historical decision.');
    } finally { if (mounted.current) setExporting(null); }
  }
  return <section aria-label="Decision history" className="border-t pt-3 space-y-3 min-w-0">
    <h4 className="font-medium">Decision history</h4>
    <p className="text-xs text-muted-foreground">Private retained decisions and their original evidence. Saved is a workflow status, not a pursued acquisition. Later corrections do not rewrite earlier records.</p>
    <button type="button" className={buttonClass} disabled={history.isFetching || !!exporting} onClick={() => { setOpened(true); if (opened) void history.refetch(); }}>{opened ? 'Refresh decision history' : 'Load decision history'}</button>
    {opened && history.isLoading && <p role="status">Loading decision history…</p>}
    {opened && history.isError && <p role="alert">Could not load decision history. Previously loaded entries are hidden; refresh to retry.</p>}
    {error && <p role="alert">{error}</p>}
    {opened && !history.isError && history.data && <>
      {!history.data.items.length ? <p>No captured decisions on this page.</p> : <ol className="space-y-3">
        {history.data.items.map(event => <li key={event.id} className="rounded border p-3 space-y-2 break-words" aria-label={`Decision version ${event.review_version}`}>
          <p className="font-medium">Decision version {event.review_version} · Review: {event.review_status}</p>
          <p className="text-sm">Acquisition decision: {event.acquisition_decision ?? 'Not specified'}</p>
          <p className="text-xs">Recorded: {event.recorded_at} · Actor: {event.actor_id ?? 'Unavailable'}</p>
          <p className="text-sm whitespace-pre-wrap">Rationale: {event.rationale ?? 'Not supplied'}</p>
          <p className="text-sm whitespace-pre-wrap">Investment thesis: {event.investment_thesis ?? 'Not supplied'}</p>
          <p className="text-sm">Reason codes: {event.reason_codes.length ? event.reason_codes.join(', ') : 'Not supplied'}</p>
          <p className="text-xs">Evidence basis: {event.capture_basis === 'displayed_basis_confirmed' ? 'Client-confirmed snapshot' : 'Server state at save; no displayed-evidence attestation'}</p>
          {event.supersedes_event_id && <p className="text-xs break-all">Corrects decision: {event.supersedes_event_id}</p>}
          <details className="text-xs"><summary>Historical snapshot contract</summary><p>Schema: {event.schema_version} · Method: {event.method}</p><p className="break-all">Evidence fingerprint: {event.evidence_fingerprint}</p><p className="break-all">Snapshot SHA-256: {event.snapshot_sha256}</p><p className="break-all">Event: {event.id}</p></details>
          <div className="flex flex-wrap gap-2">
            <button type="button" className={buttonClass} disabled={!!exporting} onClick={() => void download(event.id, 'json')}>Export decision {event.review_version} JSON</button>
            <button type="button" className={buttonClass} disabled={!!exporting} onClick={() => void download(event.id, 'markdown')}>Export decision {event.review_version} Markdown</button>
            {onSelectCorrection && <button type="button" className={buttonClass} disabled={!!exporting} onClick={() => onSelectCorrection(event.id)}>Correct decision {event.review_version}</button>}
          </div>
        </li>)}
      </ol>}
      <div className="flex flex-wrap gap-2"><button type="button" className={buttonClass} disabled={offset === 0 || history.isFetching || !!exporting} onClick={() => setOffset(value => Math.max(0, value - 50))}>Newer decisions</button><button type="button" className={buttonClass} disabled={!history.data.has_more || history.data.next_offset == null || history.isFetching || !!exporting} onClick={() => setOffset(history.data?.next_offset ?? offset)}>Older decisions</button></div>
    </>}
  </section>;
}
