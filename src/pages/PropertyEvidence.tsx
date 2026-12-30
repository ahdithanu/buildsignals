import { useEffect, useRef, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useParams } from 'react-router-dom';
import { ApiError } from '@/api/client';
import { evidenceFactKeys, propertyEvidenceApi, type EvidenceClaimInput, type EvidenceFactKey } from '@/api/propertyEvidence';
import { Layout } from '@/components/Layout';
import { useAuth } from '@/contexts/AuthContext';

const labels: Record<EvidenceFactKey, string> = { address: 'Address', city: 'City', state: 'State', zip_code: 'ZIP code', county: 'County', parcel_id: 'Parcel ID', unit_count: 'Unit count', owner_of_record: 'Owner of record' };
const factLabels = { recorded: 'Recorded value', missing: 'Missing fact', conflict: 'Conflicting recorded values', incomplete: 'Incomplete evidence' };
const warningLabels: Record<string, string> = {
  missing_reference: 'Source reference is missing.',
  missing_checked_date: 'Date checked is missing.',
  recheck_due: 'Recheck suggested: the source was checked more than 90 days ago.',
  unconfirmed_match: 'The evidence match to this property is unconfirmed.',
  imported_row_source_association: 'The imported CSV reference is a row-level source association, not field-level verification.',
  apparent_difference_check_as_of_and_property_match: 'Different recorded assertions may reflect as-of dates or an uncertain property match; review the sources.',
  evidence_truncated: 'The evidence history is truncated. Additional claims may change missing/conflict status.',
};
const warningText = (code: string) => warningLabels[code] ?? code;

const fitLabels = { fit: 'Fits stated criteria', excluded: 'Excluded', unknown: 'Unknown', not_configured: 'No saved buy box' };
const buttonClass = 'rounded border px-3 py-2 text-sm font-medium disabled:opacity-50 disabled:cursor-not-allowed';
const inputClass = 'block w-full rounded border bg-background p-2 font-normal';
interface Draft { fact_key: EvidenceFactKey; value: string; source_name: string; source_reference: string; checked_date: string; as_of_date: string; note: string; property_match: EvidenceClaimInput['property_match'] }
const emptyDraft: Draft = { fact_key: 'unit_count', value: '', source_name: '', source_reference: '', checked_date: '', as_of_date: '', note: '', property_match: 'unconfirmed' };
function claimPayload(draft: Draft): EvidenceClaimInput {
  let value: string | number = draft.value.trim();
  if (!value) throw new Error('Enter a recorded value. Missing facts should stay missing.');
  if (draft.fact_key === 'unit_count') {
    if (!/^\d+$/.test(value) || Number(value) > 1_000_000) throw new Error('Unit count must be a whole number from 0 to 1000000.');
    value = Number(value);
  }
  return { fact_key: draft.fact_key, value, source_name: draft.source_name.trim() || null,
    source_reference: draft.source_reference.trim() || null, checked_date: draft.checked_date || null,
    as_of_date: draft.as_of_date || null, note: draft.note.trim() || null, property_match: draft.property_match };
}

export default function PropertyEvidence() {
  const { propertyId = '' } = useParams<{ propertyId: string }>();
  const { user, organizationId, role, isDemo } = useAuth();
  const queryClient = useQueryClient();
  const scope = JSON.stringify([user?.id, organizationId, role, isDemo, propertyId]);
  const scopeRef = useRef(scope); scopeRef.current = scope;
  const revision = useRef(0);
  const [draft, setDraft] = useState<Draft>({ ...emptyDraft });
  const [reasons, setReasons] = useState<Record<string, string>>({});
  const [pending, setPending] = useState<'claim' | 'withdraw' | 'export' | 'refresh' | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const canWrite = !isDemo && (role === 'admin' || role === 'editor');
  const queryKey = ['property-evidence', user?.id, organizationId, role, propertyId];
  const result = useQuery({ queryKey, queryFn: () => propertyEvidenceApi.get(propertyId), enabled: !!user && !isDemo && !!propertyId });
  const view = !result.isError && !result.isLoading ? result.data : undefined;

  useEffect(() => {
    revision.current += 1;
    setDraft({ ...emptyDraft }); setReasons({}); setPending(null); setError(null); setNotice(null);
    return () => { revision.current += 1; };
  }, [scope]);
  function edit<K extends keyof Draft>(field: K, value: Draft[K]) { setDraft(previous => ({ ...previous, [field]: value })); setNotice(null); }
  async function addClaim(event: React.FormEvent) {
    event.preventDefault();
    if (!canWrite || pending || !view) return;
    let data: EvidenceClaimInput;
    try { data = claimPayload(draft); } catch (cause) { setError((cause as Error).message); return; }
    const operation = ++revision.current, expectedScope = scope;
    setPending('claim'); setError(null); setNotice(null);
    try {
      const response = await propertyEvidenceApi.add(propertyId, data);
      if (operation !== revision.current || scopeRef.current !== expectedScope) return;
      await queryClient.invalidateQueries({ queryKey });
      if (operation !== revision.current || scopeRef.current !== expectedScope) return;
      setNotice(response.claim.withdrawn_at ? 'Identical evidence already exists in withdrawn history. It was not reactivated.' : response.created ? 'Recorded unreviewed evidence. Imported facts and buy-box inputs were not changed.' : 'This evidence was already recorded. No duplicate claim was added.');
    } catch (cause) {
      if (operation === revision.current && scopeRef.current === expectedScope) setError(cause instanceof Error ? cause.message : 'Evidence could not be saved. Your draft is preserved.');
    } finally { if (operation === revision.current && scopeRef.current === expectedScope) setPending(null); }
  }
  async function withdraw(claimId: string) {
    if (!canWrite || pending) return;
    const reason = reasons[claimId]?.trim();
    if (!reason) { setError('Enter a withdrawal reason. The original evidence will remain in history.'); return; }
    const operation = ++revision.current, expectedScope = scope;
    setPending('withdraw'); setError(null); setNotice(null);
    try {
      const response = await propertyEvidenceApi.withdraw(propertyId, claimId, reason);
      if (operation !== revision.current || scopeRef.current !== expectedScope) return;
      await queryClient.invalidateQueries({ queryKey });
      if (operation === revision.current && scopeRef.current === expectedScope) setNotice(response.changed ? 'Evidence withdrawn from active comparison; its value and sources remain in history.' : 'Evidence was already withdrawn. Its original history remains unchanged.');
    } catch (cause) {
      if (operation === revision.current && scopeRef.current === expectedScope) setError(cause instanceof Error ? cause.message : 'Evidence could not be withdrawn. Your reason is preserved.');
    } finally { if (operation === revision.current && scopeRef.current === expectedScope) setPending(null); }
  }
  async function refresh() {
    if (pending) return;
    const operation = ++revision.current, expectedScope = scope;
    setPending('refresh'); setError(null); setNotice(null);
    try {
      const response = await result.refetch();
      if (response.isError) throw new Error('Could not refresh evidence. Your draft is preserved.');
      if (operation === revision.current && scopeRef.current === expectedScope) setNotice('Evidence refreshed. Your draft is preserved.');
    } catch (cause) {
      if (operation === revision.current && scopeRef.current === expectedScope) setError(cause instanceof Error ? cause.message : 'Could not refresh evidence.');
    } finally { if (operation === revision.current && scopeRef.current === expectedScope) setPending(null); }
  }
  async function exportSnapshot() {
    if (!view || pending) return;
    const operation = ++revision.current, expectedScope = scope;
    setPending('export'); setError(null); setNotice(null);
    try {
      const download = await propertyEvidenceApi.export(propertyId, view.snapshot_fingerprint);
      if (operation !== revision.current || scopeRef.current !== expectedScope) return;
      const url = URL.createObjectURL(download.blob), anchor = document.createElement('a');
      anchor.href = url; anchor.download = download.filename || 'property-evidence.json'; anchor.click(); URL.revokeObjectURL(url);
      setNotice('Exported the displayed evidence snapshot with sources, conflicts and missing facts.');
    } catch (cause) {
      if (operation === revision.current && scopeRef.current === expectedScope) setError(cause instanceof ApiError && cause.status === 409 ? 'Evidence changed before export. Refresh evidence before exporting again; your draft is preserved.' : cause instanceof Error ? cause.message : 'Export failed.');
    } finally { if (operation === revision.current && scopeRef.current === expectedScope) setPending(null); }
  }

  return <Layout><div className="p-4 md:p-6 pb-24 md:pb-6 space-y-6 min-w-0 break-words">
    <header className="space-y-2"><h2 className="text-xl font-semibold">Property evidence</h2><p className="text-sm text-muted-foreground">Review recorded property facts, sources, conflicts and missing information. Evidence remains unreviewed and not independently verified.</p><div className="flex flex-wrap gap-4 text-sm"><Link to="/property-intake" className="underline">Back to property intake</Link><Link to="/property-buy-box" className="underline">Review saved buy box</Link><Link to="/property-review" className="underline">View review queue</Link><Link to={`/property-brief/${encodeURIComponent(propertyId)}`} className="underline">View brief</Link></div></header>
    {isDemo ? <p role="status">Sign in to a private workspace to review property evidence.</p> : <>
      <div className="flex flex-wrap gap-2"><button className={buttonClass} disabled={!!pending} onClick={() => void refresh()}>Refresh evidence</button><button className={buttonClass} disabled={!!pending || !view} onClick={() => void exportSnapshot()}>{pending === 'export' ? 'Exporting…' : 'Export evidence JSON'}</button></div>
      {error && <p role="alert" className="text-sm text-destructive">{error}</p>}{notice && <p role="status" className="text-sm">{notice}</p>}
      {result.isLoading ? <p role="status">Loading property evidence…</p> : result.isError ? <p role="alert">Could not load property evidence. Previously loaded facts are hidden; refresh to retry. Your draft is preserved.</p> : view && <>
        <section aria-label="Evidence snapshot" className="rounded border p-4 space-y-2"><h3 className="font-semibold">{view.property.address}</h3><p className="text-sm">{view.property.city}, {view.property.state} {view.property.zip_code ?? ''}</p><p className="text-sm">Imported row source: {view.property.source_name ?? 'Not provided'} · Record: {view.property.source_record_id ?? 'Not provided'}</p><p className="text-sm">As-of date: {view.as_of_date} · Method: {view.method}</p><p className="text-xs break-all">Snapshot: {view.snapshot_fingerprint}</p><p className="text-xs text-muted-foreground">Current recorded evidence is read together in one workspace snapshot; this does not establish historical availability.</p><details className="text-xs"><summary>Snapshot contract details</summary><p>{view.read_contract}</p></details><p className="text-sm">Recorded claim coverage: {view.coverage_complete ? 'All currently stored claims for this property are included' : 'Incomplete'}</p>{!view.coverage_complete && <p role="alert">Additional evidence may change missing/conflict status. This incomplete view cannot establish that facts are absent or conflict-free.</p>}<p className="text-sm">Recheck policy: a source checked more than {view.recheck_after_days} days ago gets a reminder. A reminder does not establish that a fact is invalid; checked dates are analyst-provided.</p></section>
        <section aria-label="Property facts" className="space-y-3"><h3 className="font-semibold">Facts and missing information</h3><div className="grid gap-3 lg:grid-cols-2">{view.facts.map(fact => <article aria-label={fact.label} key={fact.fact_key} className="rounded border p-4 space-y-2 min-w-0"><h4 className="font-semibold">{fact.label}</h4><p className="font-medium">{factLabels[fact.status]}</p>{fact.values.length ? <ul className="space-y-2">{fact.values.map((item, index) => <li key={index}><p className="text-sm">Recorded value: {String(item.value)}</p><p className="text-xs text-muted-foreground">Evidence: {item.claim_ids.map(id => view.claims.find(claim => claim.id === id)?.source_name || (id.startsWith('import:') ? 'Imported CSV row' : 'Manual claim without source name')).join('; ')}</p></li>)}</ul> : <p className="text-sm">{fact.status === 'incomplete' ? 'No value is visible in this incomplete view.' : 'No recorded value is available.'}</p>}{fact.status === 'conflict' && <p className="text-sm">Different active recorded values need review. Recency does not resolve them automatically.</p>}{fact.warnings.map((warning, index) => <p className="text-sm text-muted-foreground" key={index}>{warningText(warning)}</p>)}</article>)}</div></section>
        <section aria-label="Recorded buy-box fit" className="rounded border p-4 space-y-2"><h3 className="font-semibold">Buy-box fit from imported facts</h3><p className="text-sm font-medium">{fitLabels[view.recorded_fit.status]}</p><p className="text-sm">Manual evidence does not replace imported facts or change buy-box inputs or underwriting.</p>{view.buy_box && <p className="text-sm">{view.buy_box.name} · version {view.buy_box.version}</p>}<ul className="text-sm space-y-1">{view.recorded_fit.checks.map(check => <li key={check.criterion}>{check.explanation}</li>)}</ul></section>
        <section aria-label="Unconnected research areas" className="grid gap-3 md:grid-cols-2">{(['development', 'financing'] as const).map(key => <article className="rounded border p-4 space-y-2" key={key}><h3 className="font-semibold">{key === 'development' ? 'Development evidence' : 'Financing evidence'}</h3><p className="text-sm font-medium">Not connected · Unknown</p><p className="text-sm">{view.coverage[key].explanation}</p></article>)}</section>
      </>}
      <section aria-label="Add manual evidence" className="rounded border p-4 space-y-3">
        <h3 className="font-semibold">Add manual evidence</h3><p className="text-sm">Record a sourced assertion about this property. A reference or analyst property-match assertion is not independent verification. Imported CSV references are source associations, not proof for every field.</p>
        {!canWrite && <p className="text-sm">You have read-only access. An editor or administrator can add or withdraw evidence.</p>}
        <form onSubmit={event => void addClaim(event)} className="space-y-3">
          <fieldset disabled={!canWrite || !!pending || !view} className="grid gap-3 sm:grid-cols-2">
            <label className="text-sm font-medium">Fact<select aria-label="Fact" className={inputClass} value={draft.fact_key} onChange={event => edit('fact_key', event.target.value as EvidenceFactKey)}>{evidenceFactKeys.map(key => <option value={key} key={key}>{labels[key]}</option>)}</select></label>
            <label className="text-sm font-medium">Recorded value<input className={inputClass} value={draft.value} maxLength={500} onChange={event => edit('value', event.target.value)} inputMode={draft.fact_key === 'unit_count' ? 'numeric' : 'text'} /></label>
            <label className="text-sm font-medium">Source name<input className={inputClass} value={draft.source_name} maxLength={255} onChange={event => edit('source_name', event.target.value)} /></label>
            <label className="text-sm font-medium">Source reference<input className={inputClass} value={draft.source_reference} maxLength={2048} onChange={event => edit('source_reference', event.target.value)} /></label>
            <label className="text-sm font-medium">Date checked<input className={inputClass} type="date" value={draft.checked_date} onChange={event => edit('checked_date', event.target.value)} /></label>
            <label className="text-sm font-medium">Fact as-of date<input className={inputClass} type="date" value={draft.as_of_date} onChange={event => edit('as_of_date', event.target.value)} /></label>
            <label className="text-sm font-medium">Property match<select aria-label="Property match" className={inputClass} value={draft.property_match} onChange={event => edit('property_match', event.target.value as Draft['property_match'])}><option value="unconfirmed">Unconfirmed</option><option value="analyst_asserted">Analyst asserts property match</option></select></label>
            <label className="text-sm font-medium sm:col-span-2">Evidence note<textarea className={inputClass} value={draft.note} maxLength={1000} onChange={event => edit('note', event.target.value)} /></label>
          </fieldset>
          <p className="text-xs text-muted-foreground">Date checked describes source review; fact as-of date describes the assertion. Neither is a trusted first-receipt timestamp. Missing references and dates remain visible as gaps.</p>
          <button type="submit" className={buttonClass} disabled={!canWrite || !!pending || !view}>{pending === 'claim' ? 'Recording…' : 'Record evidence claim'}</button>
        </form>
      </section>
      {view && <section aria-label="Evidence sources and history" className="space-y-3"><h3 className="font-semibold">Sources and retained history</h3><p className="text-sm">Active claims: {view.summary.active_claim_count} · Withdrawn claims: {view.summary.withdrawn_claim_count}. All evidence is unreviewed and not independently verified.</p>
        {!view.claims.length && <p className="text-sm">No evidence claims are available in this view.</p>}
        <div className="grid gap-3 lg:grid-cols-2">{view.claims.map(claim => <article aria-label={`Evidence ${claim.id}`} className="rounded border p-4 space-y-2 min-w-0" key={claim.id}>
          <h4 className="font-medium">{labels[claim.fact_key]}: {String(claim.value)}</h4><p className="text-sm">{claim.origin === 'csv_import' ? 'Imported CSV row association' : 'Manual evidence claim'} · {claim.withdrawn_at ? 'Withdrawn' : 'Active'}</p>
          <p className="text-sm">Source: {claim.source_name ?? 'Not provided'}</p><p className="text-sm">Reference: {claim.source_reference ?? 'Not provided'}</p><p className="text-sm">Checked: {claim.checked_date ?? 'Missing'} · Fact as of: {claim.as_of_date ?? 'Missing'}</p>
          <p className="text-sm">Property match: {claim.property_match === 'analyst_asserted' ? 'Analyst asserted; not independently verified' : 'Unconfirmed'}</p><p className="text-xs text-muted-foreground">Recorded: {claim.created_at} · Actor: {claim.created_by ?? 'Unavailable'}</p>
          {claim.note && <p className="text-sm">Note: {claim.note}</p>}{claim.warnings.map((warning, index) => <p className="text-sm text-muted-foreground" key={index}>{warningText(warning)}</p>)}
          {claim.withdrawn_at ? <div className="text-sm space-y-1"><p>Withdrawn: {claim.withdrawn_at} · Actor: {claim.withdrawn_by ?? 'Unavailable'}</p><p>Withdrawal reason: {claim.withdrawal_reason ?? 'Unavailable'}</p><p>Original value and sources remain in history.</p></div> : claim.origin === 'manual' && canWrite && <div className="space-y-2"><label className="block text-sm font-medium">Withdrawal reason for {claim.id}<input className={inputClass} value={reasons[claim.id] ?? ''} maxLength={1000} disabled={!!pending} onChange={event => setReasons(previous => ({ ...previous, [claim.id]: event.target.value }))} /></label><button className={buttonClass} disabled={!!pending} onClick={() => void withdraw(claim.id)}>Withdraw evidence {claim.id}</button></div>}
        </article>)}</div>
      </section>}
    </>}
  </div></Layout>;
}
