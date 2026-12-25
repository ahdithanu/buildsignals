import { useEffect, useRef, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { ApiError } from '@/api/client';
import { propertyBuyBoxApi, type PropertyBuyBox as SavedBox, type PropertyBuyBoxInput, type PropertyFitStatus } from '@/api/propertyBuyBox';
import { Layout } from '@/components/Layout';
import { useAuth } from '@/contexts/AuthContext';

interface Draft { name: string; state: string; county: string; min: string; max: string }
const emptyDraft: Draft = { name: '', state: '', county: '', min: '', max: '' };
const buttonClass = 'rounded border px-3 py-2 text-sm font-medium disabled:opacity-50 disabled:cursor-not-allowed';
const inputClass = 'block w-full rounded border bg-background p-2 font-normal';
const fitLabels: Record<PropertyFitStatus, string> = { fit: 'Fits stated criteria', excluded: 'Excluded', unknown: 'Unknown', not_configured: 'No buy box saved' };
const checkLabels = { match: 'Match', excluded: 'Excluded', unknown: 'Unknown', not_applied: 'Not applied' };
function fromSaved(box: SavedBox | null): Draft {
  return box ? { name: box.name, state: box.state ?? '', county: box.county ?? '', min: box.min_units == null ? '' : String(box.min_units), max: box.max_units == null ? '' : String(box.max_units) } : { ...emptyDraft };
}
function payload(draft: Draft, version: number): PropertyBuyBoxInput {
  const parseUnits = (text: string) => {
    if (!text.trim()) return null;
    if (!/^\d+$/.test(text) || Number(text) > 1_000_000) throw new Error('Unit bounds must be whole numbers from 0 to 1000000.');
    return Number(text);
  };
  const min = parseUnits(draft.min), max = parseUnits(draft.max);
  const name = draft.name.trim(), state = draft.state.trim().toUpperCase() || null, county = draft.county.trim() || null;
  if (!name) throw new Error('Enter a buy box name.');
  if (county && !state) throw new Error('Choose a state when specifying a county.');
  if (!state && !county && min === null && max === null) throw new Error('Choose at least one geographic or unit criterion.');
  if (min !== null && max !== null && min > max) throw new Error('Minimum units cannot exceed maximum units.');
  return { name, state, county, min_units: min, max_units: max, expected_version: version };
}
function criteriaText(box: SavedBox) {
  const units = box.min_units === null && box.max_units === null ? 'Units not constrained' : `Units ${box.min_units ?? 'any'}–${box.max_units ?? 'any'} (inclusive)`;
  return `${box.state ? `State ${box.state}` : 'State not constrained'} · ${box.county ? `County ${box.county}` : 'County not constrained'} · ${units}`;
}

export default function PropertyBuyBox() {
  const { user, organizationId, role, isDemo } = useAuth();
  const queryClient = useQueryClient();
  const scope = JSON.stringify([user?.id, organizationId, role, isDemo]);
  const scopeRef = useRef(scope); scopeRef.current = scope;
  const revision = useRef(0);
  const initialized = useRef(false);
  const [draft, setDraft] = useState<Draft>({ ...emptyDraft });
  const [draftVersion, setDraftVersion] = useState(0);
  const [offset, setOffset] = useState(0);
  const [pending, setPending] = useState<'save' | 'reload' | 'export' | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [stale, setStale] = useState(false);
  const canWrite = !isDemo && (role === 'admin' || role === 'editor');
  const queryKey = ['property-buy-box-results', organizationId, user?.id, role];
  const results = useQuery({ queryKey: [...queryKey, offset], queryFn: () => propertyBuyBoxApi.properties(offset), enabled: !!user && !isDemo });
  const applied = results.data?.buy_box ?? null;
  const dirty = JSON.stringify(draft) !== JSON.stringify(fromSaved(applied)) || draftVersion !== (applied?.version ?? 0);

  useEffect(() => {
    revision.current += 1; initialized.current = false;
    setDraft({ ...emptyDraft }); setDraftVersion(0); setOffset(0); setPending(null); setError(null); setNotice(null); setStale(false);
    return () => { revision.current += 1; };
  }, [scope]);
  useEffect(() => {
    if (results.data && !initialized.current) {
      initialized.current = true;
      setDraft(fromSaved(results.data.buy_box)); setDraftVersion(results.data.buy_box?.version ?? 0);
    }
  }, [results.data]);

  function edit(field: keyof Draft, value: string) { setDraft(previous => ({ ...previous, [field]: value })); setNotice(null); }
  function preset() { setDraft({ name: 'Columbus multifamily pilot', state: 'OH', county: 'Franklin', min: '20', max: '100' }); setError(null); setNotice(null); }
  async function save(event: React.FormEvent) {
    event.preventDefault();
    if (!canWrite || pending || stale) return;
    let body: PropertyBuyBoxInput;
    try { body = payload(draft, draftVersion); } catch (cause) { setError((cause as Error).message); return; }
    const operation = ++revision.current, expectedScope = scope;
    setPending('save'); setError(null); setNotice(null);
    try {
      const response = await propertyBuyBoxApi.save(body);
      if (operation !== revision.current || scopeRef.current !== expectedScope) return;
      if (!response.buy_box) throw new Error('The saved buy box could not be confirmed. Reload saved criteria.');
      setDraft(fromSaved(response.buy_box)); setDraftVersion(response.buy_box.version); setOffset(0); setStale(false);
      await queryClient.invalidateQueries({ queryKey });
      if (operation === revision.current && scopeRef.current === expectedScope) setNotice(`Saved buy box version ${response.buy_box.version}.`);
    } catch (cause) {
      if (operation !== revision.current || scopeRef.current !== expectedScope) return;
      if (cause instanceof ApiError && cause.status === 409) {
        setStale(true); setError('Another editor changed the saved buy box. Your draft is preserved. Reload saved criteria before saving again.');
      } else setError(cause instanceof Error ? cause.message : 'Saving failed. Your draft is preserved.');
    } finally { if (operation === revision.current && scopeRef.current === expectedScope) setPending(null); }
  }
  async function reload() {
    if (pending) return;
    const operation = ++revision.current, expectedScope = scope;
    setPending('reload'); setError(null); setNotice(null);
    try {
      const response = await propertyBuyBoxApi.get();
      if (operation !== revision.current || scopeRef.current !== expectedScope) return;
      setDraft(fromSaved(response.buy_box)); setDraftVersion(response.buy_box?.version ?? 0); setStale(false); setOffset(0); initialized.current = true;
      await queryClient.invalidateQueries({ queryKey });
      if (operation === revision.current && scopeRef.current === expectedScope) setNotice('Reloaded saved criteria; the previous draft was discarded.');
    } catch (cause) {
      if (operation === revision.current && scopeRef.current === expectedScope) setError(cause instanceof Error ? cause.message : 'Could not reload saved criteria. Your draft is preserved.');
    } finally { if (operation === revision.current && scopeRef.current === expectedScope) setPending(null); }
  }
  async function exportPage() {
    if (pending || !results.data) return;
    const operation = ++revision.current, expectedScope = scope;
    setPending('export'); setError(null); setNotice(null);
    try {
      const download = await propertyBuyBoxApi.export(offset, applied?.version ?? 0);
      if (operation !== revision.current || scopeRef.current !== expectedScope) return;
      const url = URL.createObjectURL(download.blob), anchor = document.createElement('a');
      anchor.href = url; anchor.download = download.filename || 'property-fit.csv'; anchor.click(); URL.revokeObjectURL(url);
      setNotice(`Exported current page${download.exportedCount === null ? '' : `: ${download.exportedCount} properties`}. ${download.omittedCount === null ? 'Other pages are excluded.' : `${download.omittedCount} properties outside this page were excluded.`} CSV includes the criteria version, explanations and sources.`);
    } catch (cause) {
      if (operation !== revision.current || scopeRef.current !== expectedScope) return;
      setError(cause instanceof ApiError && cause.status === 409 ? 'Saved criteria changed before export. Refresh results before exporting again; your draft is preserved.' : cause instanceof Error ? cause.message : 'Export failed.');
    } finally { if (operation === revision.current && scopeRef.current === expectedScope) setPending(null); }
  }

  return <Layout><div className="p-4 md:p-6 pb-24 md:pb-6 space-y-6 min-w-0">
    <header className="space-y-2"><h2 className="text-xl font-semibold">Property buy box</h2><p className="text-sm text-muted-foreground">Compare imported, unreviewed property facts with your saved criteria. Evidence remains unreviewed.</p><div className="flex flex-wrap gap-4"><Link to="/property-intake" className="text-sm underline">Back to property intake</Link><Link to="/property-review" className="text-sm underline">View review queue</Link></div></header>
    {isDemo ? <p role="status">Sign in to a private workspace to use a property buy box.</p> : <>
      <section aria-label="Saved buy box editor" className="rounded border p-4 space-y-4">
        <h3 className="font-semibold">Saved buy box</h3>
        <p className="text-sm">Save state, county and inclusive unit bounds for this workspace. Blank bounds are unconstrained. County names match the imported text without case differences.</p>
        {!canWrite && <p className="text-sm">You have read-only access. An editor or administrator can save criteria.</p>}
        <form onSubmit={event => void save(event)} className="space-y-4">
          <fieldset disabled={!canWrite || !!pending || results.isLoading || results.isError} className="grid gap-3 sm:grid-cols-2">
            <label className="text-sm font-medium sm:col-span-2">Buy box name<input className={inputClass} value={draft.name} maxLength={120} onChange={event => edit('name', event.target.value)} /></label>
            <label className="text-sm font-medium">State<input className={inputClass} value={draft.state} maxLength={2} placeholder="OH" onChange={event => edit('state', event.target.value.toUpperCase())} /></label>
            <label className="text-sm font-medium">County<input className={inputClass} value={draft.county} maxLength={100} placeholder="Franklin" onChange={event => edit('county', event.target.value)} /></label>
            <label className="text-sm font-medium">Minimum units<input type="number" className={inputClass} value={draft.min} min={0} max={1000000} step={1} onChange={event => edit('min', event.target.value)} /></label>
            <label className="text-sm font-medium">Maximum units<input type="number" className={inputClass} value={draft.max} min={0} max={1000000} step={1} onChange={event => edit('max', event.target.value)} /></label>
            <button type="button" className={buttonClass} onClick={preset}>Use Ohio pilot preset</button>
          </fieldset>
          <p className="text-xs text-muted-foreground">The Ohio preset fills a draft for OH / Franklin / 20–100 units. It takes effect after Save buy box.</p>
          {dirty && <p className="text-sm">Unsaved draft. Results use the saved criteria below.</p>}
          <div className="flex flex-wrap gap-2"><button type="submit" className={buttonClass} disabled={!canWrite || !!pending || stale || results.isLoading || results.isError}>{pending === 'save' ? 'Saving…' : 'Save buy box'}</button><button type="button" className={buttonClass} disabled={!!pending || results.isLoading} onClick={() => void reload()}>Reload saved buy box</button></div>
          <p className="text-xs text-muted-foreground">Reload saved criteria discards unsaved changes.</p>
        </form>
        {error && <p role="alert" className="text-sm text-destructive break-words">{error}</p>}{notice && <p role="status" className="text-sm break-words">{notice}</p>}
      </section>
      <section aria-label="Applied saved buy box" className="rounded border p-4 space-y-2">
        <h3 className="font-semibold">Applied saved criteria</h3>
        {results.isLoading ? <p role="status">Loading saved criteria…</p> : results.isError ? <div><p role="alert">Could not load saved criteria and fit results.</p><button className={buttonClass} onClick={() => void results.refetch()}>Retry fit results</button></div> : applied ? <><p className="text-sm">{applied.name} · version {applied.version}</p><p className="text-sm">{criteriaText(applied)}</p><p className="text-xs text-muted-foreground">Method: property-buy-box-v1. Fit describes stated criteria on unreviewed facts.</p></> : <p className="text-sm">No saved buy box. Properties remain unconfigured until an editor saves criteria.</p>}
      </section>
      <section aria-label="Property fit results" className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2"><h3 className="font-semibold">Imported property fit</h3><button className={buttonClass} disabled={!!pending || results.isLoading || results.isError} onClick={() => void exportPage()}>Export fit results CSV</button></div>
        <p className="text-xs text-muted-foreground">Export contains this page, up to 100 properties, with sources and the saved criteria version. Other pages are excluded.</p>
        {!results.isLoading && !results.isError && !results.data?.items.length && <p className="text-sm">No imported properties yet. <Link to="/property-intake" className="underline">Import your property CSV</Link>.</p>}
        {!results.isError && !!results.data?.items.length && <><p className="text-sm">Showing {offset + 1}–{offset + results.data.items.length} properties{results.data.has_more ? '; more properties available.' : '.'}</p><div className="grid gap-3 lg:grid-cols-2">{results.data.items.map(({ property, fit }) => <article aria-label={property.address} key={property.id} className="rounded border p-4 text-sm space-y-2 min-w-0 break-words">
          <h4 className="font-semibold">{property.address}</h4><Link className="inline-block underline" to={`/property-evidence/${encodeURIComponent(property.id)}`}>View evidence</Link><Link className="inline-block underline ml-3" to={`/property-brief/${encodeURIComponent(property.id)}`}>View brief</Link><p>{property.city}, {property.state} {property.zip_code ?? ''}</p><p>Units: {property.unit_count ?? 'Unknown'} · County: {property.county ?? 'Unknown'}</p><p className="font-semibold">{fitLabels[fit.status]}</p>
          <ul className="space-y-2">{fit.checks.map(check => <li key={check.criterion}><span className="font-medium">{checkLabels[check.status]}: </span>{check.explanation}<span className="block text-xs text-muted-foreground">Recorded: {check.actual ?? 'Unknown'} · Required: {check.expected}</span></li>)}</ul>
          {!fit.checks.length && <p>Save criteria to evaluate this property.</p>}
          <p>Source: {property.source_name ?? 'Not provided'}{property.source_record_id ? ` · Record: ${property.source_record_id}` : ''}</p><p>Reference: {property.source_reference ?? 'Not provided'} · Checked: {property.checked_date ?? 'Not provided'}</p><p className="text-xs text-muted-foreground">Unreviewed · Not independently verified{fit.buy_box_version == null ? '' : ` · Buy box version ${fit.buy_box_version}`} · {fit.method}</p>
        </article>)}</div></>}
        {!results.isLoading && !results.isError && <div className="flex flex-wrap gap-2"><button className={buttonClass} disabled={offset === 0 || !!pending} onClick={() => setOffset(Math.max(0, offset - 100))}>Previous properties</button><button className={buttonClass} disabled={!results.data?.has_more || results.data.next_offset == null || !!pending} onClick={() => setOffset(results.data?.next_offset ?? offset)}>Next properties</button><button className={buttonClass} disabled={!!pending} onClick={() => void results.refetch()}>Refresh fit results</button></div>}
      </section>
    </>}
  </div></Layout>;
}
