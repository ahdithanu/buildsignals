import { useEffect, useRef, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { ApiError } from '@/api/client';
import { propertyReviewApi, decisionReasonCodes, type AcquisitionDecision, type DecisionReasonCode, type PropertyDecisionBasis, type PropertyReviewInput, type PropertyReviewFilter, type PropertyReviewItem, type PropertyReviewList, type PropertyReviewState, type PropertyReviewStatus } from '@/api/propertyReview';
import { PropertyDecisionHistory } from '@/components/PropertyDecisionHistory';
import { Layout } from '@/components/Layout';
import { useAuth } from '@/contexts/AuthContext';

const labels: Record<PropertyReviewStatus, string> = { unreviewed: 'Unreviewed', saved: 'Saved', dismissed: 'Dismissed', follow_up: 'Follow-up' };
const buttonClass = 'rounded border px-3 py-2 text-sm font-medium disabled:opacity-50 disabled:cursor-not-allowed';
const inputClass = 'block w-full rounded border bg-background p-2 font-normal';

function ReviewCard({ item, scope, canWrite, blocked, onPending, onSaved }: {
  item: PropertyReviewItem; scope: string; canWrite: boolean; blocked: boolean;
  onPending: (pending: boolean) => void; onSaved: (review: PropertyReviewState) => void;
}) {
  const { property } = item;
  const [saved, setSaved] = useState(item.review);
  const [note, setNote] = useState(item.review.note ?? '');
  const [date, setDate] = useState(item.review.follow_up_date ?? '');
  const [pending, setPending] = useState(false);
  const [stale, setStale] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [captureEnabled, setCaptureEnabled] = useState(false);
  const [basis, setBasis] = useState<PropertyDecisionBasis | null>(null);
  const [basisLoading, setBasisLoading] = useState(false);
  const [acquisitionDecision, setAcquisitionDecision] = useState<AcquisitionDecision | ''>('');
  const [rationale, setRationale] = useState('');
  const [thesis, setThesis] = useState('');
  const [reasonCodes, setReasonCodes] = useState<DecisionReasonCode[]>([]);
  const [supersedesEventId, setSupersedesEventId] = useState<string | null>(null);
  const idempotencyIntent = useRef<{ signature: string; key: string } | null>(null);
  const mounted = useRef(true);
  const releasePending = useRef<(() => void) | null>(null);
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; releasePending.current?.(); releasePending.current = null; }; }, []);
  const remoteChanged = item.review.version > saved.version;
  const decisionUnavailable = captureEnabled && (!basis || basisLoading);
  async function refreshBasis() {
    if (pending || basisLoading || blocked) return;
    setBasisLoading(true); setError(null); setNotice(null);
    try {
      const response = await propertyReviewApi.decisionBasis(property.id);
      if (!mounted.current) return;
      setBasis(response); setSaved(response.brief.review); setStale(false);
      setNotice('Decision evidence refreshed. Your draft is preserved; review the snapshot before saving.');
    } catch (cause) {
      if (!mounted.current) return;
      setBasis(null); setStale(true);
      setError(cause instanceof Error ? cause.message : 'Could not load the decision evidence. Your draft is preserved.');
    } finally { if (mounted.current) setBasisLoading(false); }
  }
  async function save(status: PropertyReviewStatus) {
    if (!canWrite || pending || blocked || stale || remoteChanged || decisionUnavailable) return;
    releasePending.current = () => onPending(false);
    setPending(true); onPending(true); setError(null); setNotice(null);
    try {
      const body: PropertyReviewInput = {
        status, expected_version: saved.version, note: note.trim() || null,
        follow_up_date: status === 'follow_up' ? date || null : null,
      };
      if (captureEnabled && basis) {
        const decision = {
          expected_basis_fingerprint: basis.basis_fingerprint,
          acquisition_decision: acquisitionDecision || null,
          rationale: rationale.trim() || null, investment_thesis: thesis.trim() || null,
          reason_codes: decisionReasonCodes.filter(code => reasonCodes.includes(code)), supersedes_event_id: supersedesEventId,
        };
        const signature = JSON.stringify({ ...body, decision });
        if (idempotencyIntent.current?.signature !== signature) {
          idempotencyIntent.current = { signature, key: crypto.randomUUID() };
        }
        body.decision_capture = { ...decision, idempotency_key: idempotencyIntent.current.key };
      }
      const response = await propertyReviewApi.save(property.id, body);
      if (!mounted.current) return;
      setSaved(response.review); setNote(response.review.note ?? ''); setDate(response.review.follow_up_date ?? '');
      setNotice(`Review status saved: ${labels[response.review.status]}.${captureEnabled ? ' Decision retained with its evidence. Refresh decision evidence before the next change.' : ''}`);
      if (captureEnabled) { setBasis(null); setSupersedesEventId(null); }
      idempotencyIntent.current = null;
      onSaved(response.review);
    } catch (cause) {
      if (!mounted.current) return;
      if (cause instanceof ApiError && cause.status === 409) {
        setStale(true); setError(captureEnabled ? 'The review or evidence changed. Your draft is preserved. Refresh decision evidence and review the new basis before saving again.' : 'Another editor changed this review. Your draft is preserved. Refresh the queue before saving again.');
      } else setError(cause instanceof Error ? cause.message : 'Could not save review. Your draft is preserved.');
    } finally { releasePending.current?.(); releasePending.current = null; if (mounted.current) setPending(false); }
  }
  return <article aria-label={property.address} className="rounded border p-4 space-y-3 min-w-0 break-words">
    <div className="space-y-1"><h3 className="font-semibold">{property.address}</h3><p className="text-sm">{property.city}, {property.state} {property.zip_code ?? ''}</p><p className="text-sm">Units: {property.unit_count ?? 'Unknown'} · County: {property.county ?? 'Unknown'}</p><Link to={`/property-evidence/${encodeURIComponent(property.id)}`} className="text-sm underline">View evidence</Link><Link className="inline-block underline ml-3" to={`/property-brief/${encodeURIComponent(property.id)}`}>View brief</Link></div>
    <p className="font-medium">Review status: {labels[saved.status]}</p>
    <p className="text-sm">Follow-up date: {saved.follow_up_date ?? 'Not scheduled'}</p>
    <p className="text-xs text-muted-foreground">{saved.version ? `Review version ${saved.version}` : 'No review saved yet'} · Evidence remains unreviewed and not independently verified.</p>
    <p className="text-xs text-muted-foreground">Source: {property.source_name ?? 'Not provided'} · Checked: {property.checked_date ?? 'Not provided'}</p>
    {canWrite ? <form className="space-y-3" onSubmit={event => { event.preventDefault(); void save('saved'); }}>
      <fieldset disabled={pending || blocked} className="space-y-3 min-w-0">
        <label className="block text-sm font-medium">Review note<textarea className={inputClass} maxLength={1000} rows={3} value={note} onChange={event => { setNote(event.target.value); setNotice(null); }} /></label>
        <label className="block text-sm font-medium">Follow-up date (optional)<input type="date" className={`${inputClass} min-w-0 max-w-full`} value={date} onChange={event => { setDate(event.target.value); setNotice(null); }} /></label>
        <p className="text-xs text-muted-foreground">The date is stored only with Follow up. Other actions clear it. No reminder or outreach is sent.</p>
        <label className="flex items-start gap-2 text-sm"><input type="checkbox" disabled={basisLoading} checked={captureEnabled} onChange={event => { setCaptureEnabled(event.target.checked); setNotice(null); if (event.target.checked && !basis) void refreshBasis(); }} />Record an explicit acquisition decision</label>
        <p className="text-xs text-muted-foreground">Every review retains server state at save. Explicit decisions bind the evidence snapshot you load here. Saved does not mean pursued; no investment outcome is inferred.</p>
        {captureEnabled && <fieldset className="rounded border p-3 space-y-3 min-w-0" aria-label="Acquisition decision capture">
          <button type="button" className={buttonClass} disabled={basisLoading} onClick={() => void refreshBasis()}>Refresh decision evidence (preserve draft)</button>
          {basisLoading && <p role="status">Loading decision evidence…</p>}
          {!basis && !basisLoading && <p role="status">Load a current evidence basis before saving an explicit decision.</p>}
          {basis && <details className="text-xs space-y-2"><summary>Decision evidence basis</summary>
            <p className="break-all">Basis fingerprint: {basis.basis_fingerprint}</p>
            <p>Property: {basis.brief.evidence.property.address} · Units: {basis.brief.evidence.property.unit_count ?? 'Unknown'}</p>
            <p>Saved criteria: {basis.brief.evidence.buy_box ? `${basis.brief.evidence.buy_box.name} · version ${basis.brief.evidence.buy_box.version}` : 'Not configured'}</p>
            <p>Criteria bounds: State {basis.brief.evidence.buy_box?.state ?? 'Not set'} · County {basis.brief.evidence.buy_box?.county ?? 'Not set'} · Units {basis.brief.evidence.buy_box?.min_units ?? 'No minimum'}–{basis.brief.evidence.buy_box?.max_units ?? 'No maximum'}</p>
            <p>Recorded criteria fit: {basis.brief.evidence.recorded_fit.status}</p>
            <p>Missing facts: {basis.brief.evidence.summary.missing_fact_keys.join(', ') || 'None listed'}</p>
            <p>Conflicting facts: {basis.brief.evidence.summary.conflicting_fact_keys.join(', ') || 'None listed'}</p>
            <p>Evidence view complete: {basis.brief.evidence.coverage_complete ? 'Yes' : 'No; retained snapshot is explicitly incomplete'}</p>
            <ul className="list-disc pl-4">{basis.brief.evidence.facts.map(fact => <li key={fact.fact_key}>{fact.label}: {fact.status} · {fact.values.map(item => String(item.value)).join(' / ') || 'Unknown'}</li>)}</ul>
            <ul className="list-disc pl-4">{basis.brief.evidence.claims.map(claim => <li key={claim.id}>{claim.fact_key}: {String(claim.value)} · {claim.source_name ?? 'Unnamed source'} · {claim.source_reference ?? 'Reference missing'} · Checked: {claim.checked_date ?? 'Missing'} · Fact as of: {claim.as_of_date ?? 'Unknown'}{claim.withdrawn_at ? ' · Withdrawn; retained in history' : ''}</li>)}</ul>
            <p>Recorded claims and criteria are not independently verified. The captured basis is current recorded information, not reconstructed historical knowledge.</p>
          </details>}
          <label className="block text-sm font-medium">Acquisition decision (optional)<select className={inputClass} value={acquisitionDecision} onChange={event => setAcquisitionDecision(event.target.value as AcquisitionDecision | '')}><option value="">Not specified</option><option value="pursue">Pursue</option><option value="reject">Reject</option><option value="monitor">Monitor</option></select></label>
          <label className="block text-sm font-medium">Decision rationale<textarea className={inputClass} maxLength={2000} rows={3} value={rationale} onChange={event => setRationale(event.target.value)} /></label>
          <label className="block text-sm font-medium">Investment thesis (optional)<textarea className={inputClass} maxLength={5000} rows={3} value={thesis} onChange={event => setThesis(event.target.value)} /></label>
          <fieldset className="space-y-1"><legend className="text-sm font-medium">Decision reason codes</legend>{decisionReasonCodes.map(code => <label key={code} className="flex items-start gap-2 text-sm"><input type="checkbox" checked={reasonCodes.includes(code)} onChange={event => setReasonCodes(previous => event.target.checked ? [...previous, code] : previous.filter(value => value !== code))} />{code.replace(/_/g, ' ')}</label>)}</fieldset>
          {supersedesEventId && <p className="text-xs break-all">This entry corrects decision {supersedesEventId}. The earlier entry will remain unchanged. <button className="underline" type="button" onClick={() => setSupersedesEventId(null)}>Clear correction reference</button></p>}
        </fieldset>}
        <div className="flex flex-wrap gap-2">
          <button className={buttonClass} type="submit" disabled={stale || remoteChanged || decisionUnavailable}>Save property</button>
          <button className={buttonClass} type="button" disabled={stale || remoteChanged || decisionUnavailable} onClick={() => void save('dismissed')}>Dismiss property</button>
          <button className={buttonClass} type="button" disabled={stale || remoteChanged || decisionUnavailable} onClick={() => void save('follow_up')}>Follow up</button>
          <button className={buttonClass} type="button" disabled={stale || remoteChanged || decisionUnavailable} onClick={() => void save('unreviewed')}>Reset to unreviewed</button>
        </div>
      </fieldset>
      {pending && <p role="status" className="text-sm">Saving review…</p>}
    </form> : <p className="text-sm whitespace-pre-wrap">Review note: {saved.note ?? 'Not provided'}</p>}
    {remoteChanged && !pending && <p role="alert" className="text-sm">A newer review is available. Your draft is preserved; refresh the queue before saving.</p>}
    {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
    {notice && <p role="status" className="text-sm">{notice}</p>}
    <PropertyDecisionHistory propertyId={property.id} scope={scope} reviewVersion={saved.version} onSelectCorrection={canWrite && !blocked && !pending ? eventId => { setSupersedesEventId(eventId); setCaptureEnabled(true); void refreshBasis(); } : undefined} />
  </article>;
}

function Queue({ scope, canWrite }: { scope: string; canWrite: boolean }) {
  const queryClient = useQueryClient();
  const [filter, setFilter] = useState<PropertyReviewFilter>('all');
  const [needsRefresh, setNeedsRefresh] = useState(false);
  const [offset, setOffset] = useState(0);
  const [generation, setGeneration] = useState(0);
  const [pendingCount, setPendingCount] = useState(0);
  const [refreshing, setRefreshing] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const mounted = useRef(true);
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; }; }, []);
  const queryKey = ['property-review', scope, filter, offset];
  const results = useQuery({ queryKey, queryFn: () => propertyReviewApi.list(filter, offset), retry: false, refetchOnWindowFocus: false, refetchOnReconnect: false });
  const busy = pendingCount > 0 || refreshing;
  async function refresh() {
    if (busy) return;
    setRefreshing(true); setNotice(null);
    try {
      const response = await results.refetch();
      if (!mounted.current) return;
      if (!response.isError) { setNeedsRefresh(false); setGeneration(value => value + 1); setNotice('Queue refreshed. Unsaved review drafts were discarded.'); }
    } finally { if (mounted.current) setRefreshing(false); }
  }
  return <>
    {!canWrite && <p className="text-sm">You have read-only access. An editor or administrator can update property reviews.</p>}
    <section aria-label="Property review queue" className="space-y-4">
      <div className="flex flex-wrap items-end gap-3">
        <label className="text-sm font-medium">Review status filter<select className={inputClass} value={filter} disabled={busy} onChange={event => { setFilter(event.target.value as PropertyReviewFilter); setOffset(0); setNeedsRefresh(false); setNotice(null); }}>
          <option value="all">All properties</option><option value="unreviewed">Unreviewed</option><option value="saved">Saved</option><option value="dismissed">Dismissed</option><option value="follow_up">Follow-up</option>
        </select></label>
        <button className={buttonClass} disabled={busy || results.isLoading} onClick={() => void refresh()}>Refresh queue (discard drafts)</button>
      </div>
      <p className="text-xs text-muted-foreground">Changing the filter or page discards unsaved drafts on that page. Dismissed properties remain available in their filter.</p>
      {results.isLoading && <p role="status">Loading property reviews…</p>}
      {results.isError && <p role="alert">Could not load or refresh the queue. Any displayed properties are from the previous load; editing is paused. Retry with Refresh queue.</p>}
      {notice && <p role="status">{notice}</p>}
      {needsRefresh && <p role="status" className="text-sm">Review saved. Other drafts are preserved. Refresh the queue to update ordering and pagination; refreshing discards unsaved drafts.</p>}
      {results.data && <>
        {!results.data.items.length ? <p>No properties in this review status. <Link to="/property-intake" className="underline">Import a property CSV</Link> or choose another filter.</p> : <>
          <p className="text-sm">Showing {offset + 1}–{offset + results.data.items.length} properties{results.data.has_more ? '; more available.' : '.'}</p>
          <div className="grid gap-4 lg:grid-cols-2">{results.data.items.map(item => <ReviewCard key={`${filter}:${offset}:${generation}:${item.property.id}`} item={item} scope={scope} canWrite={canWrite} blocked={busy || results.isError || results.isFetching} onPending={pending => setPendingCount(count => Math.max(0, count + (pending ? 1 : -1)))} onSaved={review => {
            queryClient.setQueryData<PropertyReviewList>(queryKey, previous => previous ? { ...previous, items: previous.items.flatMap(row => row.property.id !== item.property.id ? [row] : filter === 'all' || review.status === filter ? [{ ...row, review }] : []) } : previous);
            setNeedsRefresh(true);
          }} />)}</div>
        </>}
        <div className="flex flex-wrap gap-2"><button className={buttonClass} disabled={offset === 0 || busy || needsRefresh || results.isFetching || results.isError} onClick={() => { setOffset(Math.max(0, offset - 50)); setNotice(null); }}>Previous reviews</button><button className={buttonClass} disabled={!results.data.has_more || results.data.next_offset == null || busy || needsRefresh || results.isFetching || results.isError} onClick={() => { setOffset(results.data?.next_offset ?? offset); setNotice(null); }}>Next reviews</button></div>
      </>}
    </section>
  </>;
}

export default function PropertyReview() {
  const { user, organizationId, role, isDemo } = useAuth();
  const scope = JSON.stringify([user?.id, organizationId, role, isDemo]);
  return <Layout><div className="p-4 md:p-6 pb-24 md:pb-6 space-y-6 min-w-0">
    <header className="space-y-2"><h2 className="text-xl font-semibold">Property review queue</h2><p className="text-sm text-muted-foreground">Save, dismiss or schedule a manual follow-up for imported properties. Review status is your workflow decision; it does not verify evidence, create a deal or change underwriting.</p><div className="flex flex-wrap gap-4 text-sm"><Link to="/property-intake" className="underline">Back to property intake</Link><Link to="/property-buy-box" className="underline">Review saved buy box</Link></div></header>
    {isDemo || !user ? <p role="status">Sign in to a private workspace to use the property review queue.</p> : <Queue key={scope} scope={scope} canWrite={role === 'admin' || role === 'editor'} />}
  </div></Layout>;
}
