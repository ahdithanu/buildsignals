import { lazy, Suspense, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Layout } from '@/components/Layout';
import { apiClient } from '@/api/client';
const GeographicMap = lazy(() => import('@/components/GeographicMap'));
type Event = { id: string; company_name: string; company_id: string; event_type: string;
 development_status: string | null; verification_status: string; confidence: number;
 address: string | null; latitude: number | null; longitude: number | null;
 source_url: string | null; observed_at: string | null; description: string | null;
 limitations: string[]; revisions?: { id: string; event_type: string; status: string | null; observed_at: string | null }[];
 revisions_truncated?: boolean; revision_semantics?: string };
type Result = { items: Event[]; has_more: boolean; predictive_status: string };
export default function CommercialRadar() {
 const [brand, setBrand] = useState('');
 const [verification, setVerification] = useState('');
 const [minimum, setMinimum] = useState('0');
 const [status, setStatus] = useState('');
 const [after,setAfter]=useState('');
 const [before,setBefore]=useState('');
 const [selected, setSelected] = useState<string | null>(null);
 const [offset, setOffset] = useState(0);
 const validConfidence = minimum.trim() !== '' && Number.isFinite(Number(minimum)) && Number(minimum) >= 0 && Number(minimum) <= 1;
 const catalog = useQuery({ queryKey: ['commercial-brands'], queryFn: () => apiClient.get<{id:string;name:string}[]>('/commercial-events/companies') });
 const result = useQuery({ queryKey: ['commercial-events', brand, verification, minimum, status, after, before, offset], enabled: validConfidence,
  queryFn: () => apiClient.get<Result>('/commercial-events', {brand_id:brand, verification_status:verification, development_status:status, observed_after:after?`${after}T00:00:00Z`:undefined, observed_before:before?`${before}T23:59:59.999999Z`:undefined, min_confidence:Number(minimum), offset, limit:100}) });
 const detail = useQuery({ queryKey: ['commercial-event', selected], enabled: !!selected,
  queryFn: () => apiClient.get<Event>(`/commercial-events/${encodeURIComponent(selected!)}`) });
 const items = result.data?.items ?? [];
 const points = items.filter(x => x.latitude != null && x.longitude != null).map(x => ({id:x.id, title:`${x.company_name}: ${x.address ?? 'Address unknown'}`, latitude:x.latitude!, longitude:x.longitude!, kind:'permit' as const}));
 const current = detail.data;
 return <Layout><section className="mx-auto max-w-7xl space-y-4 p-4" aria-label="Commercial expansion radar">
  <h1 className="text-xl font-semibold">Commercial Expansion Radar</h1>
  <p>Stored permit evidence and company matches. A match does not confirm an existing location, future opening or investment opportunity. Predictive value is unvalidated.</p>
  {catalog.isError && <p role="alert">Company catalog unavailable. <button onClick={() => void catalog.refetch()}>Retry catalog</button></p>}
  <div className="flex flex-wrap gap-4">
   <label>Company <select aria-label="Company" value={brand} onChange={e => {setBrand(e.target.value);setOffset(0);setSelected(null);}}><option value="">All configured companies</option>{catalog.data?.map(x => <option key={x.id} value={x.id}>{x.name}</option>)}</select></label>
   <label>Verification <select aria-label="Verification" value={verification} onChange={e => {setVerification(e.target.value);setOffset(0);setSelected(null);}}><option value="">All</option><option value="unverified">Unverified</option><option value="inferred">Inferred</option></select></label>
   <label>Development status <select aria-label="Development status" value={status} onChange={e => {setStatus(e.target.value);setOffset(0);setSelected(null);}}><option value="">All</option><option value="pre_approval">Pre-approval</option><option value="approved">Approved</option></select></label>
   <label>Minimum match confidence <input type="number" min="0" max="1" step="0.1" value={minimum} onChange={e => {setMinimum(e.target.value);setOffset(0);setSelected(null);}} /></label>
   <label>Observed from (UTC) <input type="date" value={after} onChange={e=>{setAfter(e.target.value);setOffset(0);setSelected(null);}} /></label>
   <label>Observed through (UTC) <input type="date" value={before} onChange={e=>{setBefore(e.target.value);setOffset(0);setSelected(null);}} /></label>
  </div>
  {!validConfidence && <p role="alert">Enter confidence between zero and one.</p>}
  {result.isPending && validConfidence && <p role="status">Loading commercial evidence…</p>}
  {result.isError && <div role="alert">Commercial evidence unavailable. <button onClick={() => void result.refetch()}>Retry</button></div>}
  {result.data && validConfidence && <>
   <p>{items.length} records on this page; {items.length-points.length} have unknown coordinates. Coordinate provenance must be reviewed in the source evidence. No new source acquisition was performed by this view.</p>
   {points.length > 0 ? <Suspense fallback={<p>Loading map…</p>}><GeographicMap points={points} onSelect={setSelected}/></Suspense> : <p>No coordinates available on this page.</p>}
   <ul aria-label="Commercial evidence">{items.map(x => <li key={x.id} className="border-b py-3"><button aria-pressed={selected===x.id} onClick={() => setSelected(x.id)}>{x.company_name} — {x.address ?? 'Address unknown'}</button><p>{x.event_type.replace(/_/g,' ')} · {x.development_status ?? 'Status unknown'} · {x.verification_status}</p></li>)}</ul>
   {items.length === 0 && <p>No commercial evidence matches these filters.</p>}
   <button disabled={offset===0 || result.isFetching} onClick={() => {setOffset(Math.max(0,offset-100));setSelected(null);}}>Previous records</button>
   <button disabled={!result.data.has_more || result.isFetching} onClick={() => {setOffset(offset+100);setSelected(null);}}>Next records</button>
  </>}
  {detail.isFetching && selected && <p role="status">Loading evidence detail…</p>}
  {detail.isError && <p role="alert">Evidence detail unavailable. <button onClick={() => void detail.refetch()}>Retry evidence</button></p>}
  {current && <section aria-label="Commercial evidence detail" className="border p-4"><h2>{current.company_name}</h2><p>{current.description ?? 'Description unknown'}</p><p>Observed: {current.observed_at ?? 'Unknown'}. Opening date and investment value: unknown.</p>
   {current.source_url && /^https?:\/\//i.test(current.source_url) ? <a href={current.source_url} target="_blank" rel="noreferrer">Source evidence</a> : <p>Source URL unavailable</p>}
   {current.limitations.map(x => <p key={x}>{x}</p>)}<h3>Retained revisions</h3><p>{current.revision_semantics}</p>{current.revisions?.map(x => <p key={x.id}>{x.event_type}: {x.status ?? 'Status unknown'} · Observed {x.observed_at ?? 'Unknown'}</p>)}{current.revisions_truncated && <p>Revision history truncated.</p>}
  </section>}
 </section></Layout>;
}
