import { useEffect, useState, useRef, type FormEvent } from 'react';
import { useAuth } from '@/contexts/AuthContext';
import { Layout } from '@/components/Layout';
import { apiClient } from '@/api/client';
type ImportResult = { imported: number; duplicates: number; errors: { row: number; reason: string }[] };
type Loan = {
    id: string;
    address: string;
    lender: string;
    current_maturity: string | null;
    evidence_status: string;
    review_status: string;
    active: boolean;
    history: Record<string, unknown>[];
    source?: string;
    date_checked?: string;
    document_number?: string; loan_reference?: string;
    maturity_date?: string;
    property_match?: string; source_status?: string;
    documents_conflict?: boolean; state?: string; county?: string; parcel_id?: string; unit_count?: number; owner_of_record?: string; origination_date?: string; balance?: string | number; balance_date?: string; deal_id?: string;
};
const fields = ['address', 'state', 'county', 'parcel_id', 'unit_count', 'owner_of_record', 'deal_id', 'lender', 'origination_date', 'maturity_date', 'balance', 'balance_date', 'document_number', 'loan_reference', 'source', 'date_checked'] as const;
const label = (name: string) => name.replace(/_/g, ' ');
export default function LoanMaturityWatchlist() {
    const { organizationId, user } = useAuth();
    return <WatchlistWorkspace key={`${organizationId}:${user?.id}`} />;
}
function WatchlistWorkspace() {
    const mounted = useRef(true);
    const sequence = useRef(0);
    useEffect(() => { mounted.current = true; return () => { mounted.current = false; }; }, []);
    const [loans, setLoans] = useState<Loan[]>([]);
    const [error, setError] = useState('');
    const [notice, setNotice] = useState('');
    const [asOf, setAsOf] = useState(new Date().toLocaleDateString('en-CA'));
    const [bucket, setBucket] = useState('');
    const [pilot, setPilot] = useState(false);
    const [inactive, setInactive] = useState(false);
    const [state, setState] = useState('');
    const [county, setCounty] = useState('');
    const [min, setMin] = useState('');
    const [max, setMax] = useState('');
    const [status, setStatus] = useState('');
    const [busy, setBusy] = useState(false);
    async function load() {
        if (!mounted.current) return;
        const request = ++sequence.current;
        setLoans([]);
        try {
            const q = new URLSearchParams({ as_of: asOf, ohio_pilot: String(pilot), include_inactive: String(inactive) });
            if (bucket)
                q.set('bucket', bucket);
            const result = await apiClient.get<Loan[]>(`/loan-watchlist?${q}`);
            if (!mounted.current || request !== sequence.current) return;
            setLoans(result);
            setError('');
        }
        catch (e) {
            if (mounted.current && request === sequence.current) setError(e instanceof Error ? e.message : 'Unable to load watchlist');
        }
    }
    useEffect(() => { void load(); }, [asOf, bucket, pilot, inactive]); // eslint-disable-line react-hooks/exhaustive-deps
    async function save(event: FormEvent<HTMLFormElement>, path: string) {
        event.preventDefault();
        setBusy(true);
        setError('');
        const form = event.currentTarget;
        const payload: Record<string, unknown> = Object.fromEntries(new FormData(form));
        for (const k of Object.keys(payload))
            if (payload[k] === '' && (k.endsWith('date') || ['date_checked', 'deal_id', 'unit_count', 'balance'].includes(k)))
                payload[k] = null;
        for (const k of ['unit_count'])
            if (payload[k] != null)
                payload[k] = Number(payload[k]);
        if (!path.includes('/history'))
            payload.documents_conflict = new FormData(form).get('documents_conflict') === 'on';
        if (path.includes('/history'))
            payload.verified = new FormData(form).get('verified') === 'on';
        try {
            await apiClient.post(path, payload);
            if (!mounted.current) return;
            form.reset();
            setNotice('Saved');
            await load();
        }
        catch (e) {
            setError(e instanceof Error ? e.message : 'Save failed');
        }
        finally {
            setBusy(false);
        }
    }
    async function download(path: string) {
        try {
            const { blob } = await apiClient.download(`/loan-watchlist/${path}`);
            if (!mounted.current) return;
            const url = URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.href = url;
            a.download = `loan-watchlist-${path}.csv`;
            a.click();
            URL.revokeObjectURL(url);
        }
        catch (e) {
            setError(e instanceof Error ? e.message : 'Download failed');
        }
    }
    const filtered = loans.filter(item => { const loan = item as Loan & {
        state: string;
        county: string;
        unit_count: number;
    }; return (!state || loan.state.toLowerCase() === state.toLowerCase()) && (!county || loan.county.toLowerCase().includes(county.toLowerCase())) && (!min || loan.unit_count != null && loan.unit_count >= Number(min)) && (!max || loan.unit_count != null && loan.unit_count <= Number(max)) && (!status || loan.review_status === status || loan.evidence_status === status); });
    return <Layout>
        <main className="p-4 md:p-6 space-y-5 [&_input]:rounded [&_input]:border [&_input]:border-border [&_input]:bg-background [&_input]:p-2 [&_select]:rounded [&_select]:border [&_select]:border-border [&_select]:bg-background [&_select]:p-2 [&_button]:rounded [&_button]:border [&_button]:border-border [&_button]:px-3 [&_button]:py-2 [&_label]:inline-flex [&_label]:flex-wrap [&_label]:items-center [&_label]:gap-2">
        <h1 className="text-2xl font-bold">Loan Maturity Watchlist</h1>
        <p>Maturity is a research signal, not a seller-intent score. Records are entered or imported; no live loan feed.</p>
    {error && <p role="alert">{error}</p>}{notice && <p role="status">{notice}</p>}
    <section className="flex flex-wrap gap-3" aria-label="Watchlist filters">
      <label>As of<input type="date" value={asOf} onChange={e => setAsOf(e.target.value)}/>
        </label>
      <label>Bucket<select value={bucket} onChange={e => setBucket(e.target.value)}>
        <option value="">All maturities</option>{['matured', 'due_within_6_months', '6_18_months', 'over_18_months', 'missing'].map(x => <option key={x}>{x}</option>)}</select>
        </label>
      <label>
        <input type="checkbox" checked={pilot} onChange={e => setPilot(e.target.checked)}/>Ohio pilot: 4–300 units, documented 6–18 months</label>
      <label>
        <input type="checkbox" checked={inactive} onChange={e => setInactive(e.target.checked)}/>Include inactive history</label>
      {[["State", state, setState], ["County", county, setCounty], ["Minimum units", min, setMin], ["Maximum units", max, setMax]].map(([name, value, set]) => <label key={name as string}>{name as string}<input value={value as string} onChange={e => (set as (s: string) => void)(e.target.value)}/>
        </label>)}
      <label>Status<select value={status} onChange={e => setStatus(e.target.value)}>{['', 'Missing', 'Unconfirmed', 'Documented', 'new', 'reviewing', 'reviewed'].map(x => <option key={x}>{x}</option>)}</select>
        </label>
    </section>
    <button onClick={() => void download('template')}>Download CSV template</button> <button onClick={() => void download('export')}>Export CSV with sources</button>
    <label>Import CSV<input type="file" accept=".csv,text/csv" onChange={async (e) => { const file = e.target.files?.[0]; if (!file)
        return; if (file.size > 1000000) {
        setError('CSV exceeds 1 MB');
        return;
    } try {
        const result = await apiClient.post<ImportResult>('/loan-watchlist/import', { csv: await file.text() });
        setNotice(`Imported ${result.imported}; duplicates skipped ${result.duplicates}.${result.errors.length ? ' ' + result.errors.map(error => `Row ${error.row}: ${error.reason}`).join('; ') : ''}`);
        await load();
    }
    catch (err) {
        setError(err instanceof Error ? err.message : 'Import failed');
    } e.target.value = ''; }}/>
        </label>
    <details>
        <summary>Add loan</summary>
        <form onSubmit={e => void save(e, '/loan-watchlist')} className="grid gap-3 sm:grid-cols-3">{fields.map(name => <label key={name}>{label(name)}<input name={name} type={name.endsWith('date') || name === 'date_checked' ? 'date' : ['unit_count', 'balance'].includes(name) ? 'number' : 'text'} required={['address', 'state', 'county', 'parcel_id', 'unit_count', 'owner_of_record', 'lender'].includes(name)} step={name === 'balance' ? '0.01' : undefined}/>
        </label>)}<label>
        <input name="documents_conflict" type="checkbox"/>Conflicting documents</label>
        <label>Source confidence<select name="source_status"><option value="uncertain">Uncertain</option><option value="confirmed">Confirmed</option></select></label>
        <label>Property match<select name="property_match">
        <option value="uncertain">Uncertain</option>
        <option value="confirmed">Confirmed</option>
        </select>
        </label>
        <label>Review status<select name="review_status">{['new', 'reviewing', 'reviewed'].map(x => <option key={x}>{x}</option>)}</select>
        </label>
        <button disabled={busy}>Save loan</button>
        </form>
        </details>
    <p>{filtered.length} loans</p>{filtered.map(loan => <article key={loan.id} className="border rounded p-4 space-y-2">
        <h2>{loan.address} — {loan.lender}</h2>
        <p>Current maturity: {loan.current_maturity ?? 'Missing'} · Evidence: {loan.evidence_status} · Review: {loan.review_status} · {loan.active ? 'Active' : 'Inactive'}</p>
        <p>State: {loan.state || 'Missing'} · County: {loan.county || 'Missing'} · Parcel: {loan.parcel_id || 'Missing'} · Units: {loan.unit_count ?? 'Missing'} · Owner: {loan.owner_of_record || 'Missing'}</p>
        <p>Origination: {loan.origination_date || 'Missing'} · Balance: {loan.balance ?? 'Missing'} · Balance date: {loan.balance_date || 'Missing'} · Deal: {loan.deal_id || 'Not linked'}</p>
        <p>Loan reference: {loan.loan_reference || 'Missing'} · Original maturity: {loan.maturity_date ?? 'Missing'} · Source: {loan.source || 'Missing'} · Checked: {loan.date_checked || 'Missing'} · Document: {loan.document_number || 'Missing'}</p>
      <label>Review status<select value={loan.review_status} onChange={async (e) => { try {
            await apiClient.patch(`/loan-watchlist/${loan.id}`, { review_status: e.target.value });
            await load();
        }
        catch (err) {
            setError(err instanceof Error ? err.message : 'Update failed');
        } }}>{['new', 'reviewing', 'reviewed'].map(x => <option key={x}>{x}</option>)}</select>
        </label>
      <label>Source confidence<select value={loan.source_status || 'uncertain'} onChange={async e=>{try{await apiClient.patch(`/loan-watchlist/${loan.id}`,{source_status:e.target.value});await load();}catch(err){setError(err instanceof Error?err.message:'Update failed');}}}><option value="uncertain">Uncertain</option><option value="confirmed">Confirmed</option></select></label>
      <label>Property match<select value={loan.property_match} onChange={async (e) => { try {
            await apiClient.patch(`/loan-watchlist/${loan.id}`, { property_match: e.target.value });
            await load();
        }
        catch (err) {
            setError(err instanceof Error ? err.message : 'Update failed');
        } }}>
        <option value="uncertain">Uncertain</option>
        <option value="confirmed">Confirmed</option>
        </select>
        </label>
      <label>
        <input type="checkbox" checked={loan.documents_conflict ?? false} onChange={async (e) => { try {
            await apiClient.patch(`/loan-watchlist/${loan.id}`, { documents_conflict: e.target.checked });
            await load();
        }
        catch (err) {
            setError(err instanceof Error ? err.message : 'Update failed');
        } }}/>Conflicting documents</label>
      <details>
        <summary>Loan history and updates</summary>
        <ul>{loan.history.map((event, index) => <li key={index}>{String(event.type)} · Maturity: {String(event.maturity_date || 'Missing')} · Source: {String(event.source || 'Missing')} · Checked: {String(event.date_checked || 'Missing')} · {event.verified ? 'Verified' : 'Unconfirmed'} · {String(event.notes || '')}</li>)}</ul>
        <form onSubmit={e => void save(e, `/loan-watchlist/${loan.id}/history`)}>
        <label>Event type<select name="type">{['extension', 'modification', 'refinance', 'release', 'assignment'].map(x => <option key={x}>{x}</option>)}</select>
        </label>
        <label>New maturity date<input type="date" name="maturity_date"/>
        </label>
        <label>History source<input name="source" required/>
        </label>
        <label>Date checked<input type="date" name="date_checked" required/>
        </label>
        <label>Notes<input name="notes"/>
        </label>
        <label>
        <input type="checkbox" name="verified"/>Verified evidence and property match</label>
        <button disabled={busy}>Save history</button>
        </form>
        </details>
        </article>)}
  </main>
        </Layout>;
}
