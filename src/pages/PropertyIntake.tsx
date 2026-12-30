import { useEffect, useRef, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { ApiError, type DownloadResponse } from '@/api/client';
import { propertyIntakeApi, type IntakePreview, type IntakeStatus } from '@/api/propertyIntake';
import { Layout } from '@/components/Layout';
import { useAuth } from '@/contexts/AuthContext';

const labels: Record<IntakeStatus, string> = { new: 'New', duplicate: 'Duplicate', conflict: 'Conflict', invalid: 'Invalid' };
const buttonClass = 'rounded border px-3 py-2 text-sm font-medium disabled:opacity-50 disabled:cursor-not-allowed';

function saveDownload(download: DownloadResponse, fallback: string) {
  const url = URL.createObjectURL(download.blob);
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = download.filename || fallback;
  anchor.click();
  URL.revokeObjectURL(url);
}

export default function PropertyIntake() {
  const { user, organizationId, role, isDemo } = useAuth();
  const queryClient = useQueryClient();
  const scope = JSON.stringify([user?.id, organizationId, role, isDemo]);
  const scopeRef = useRef(scope);
  scopeRef.current = scope;
  const revision = useRef(0);
  const fileInput = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<IntakePreview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [imported, setImported] = useState<number | null>(null);
  const [downloadNotice, setDownloadNotice] = useState<string | null>(null);
  const [pending, setPending] = useState<'preview' | 'commit' | 'download' | null>(null);
  const [offset, setOffset] = useState(0);
  const canWrite = !isDemo && (role === 'admin' || role === 'editor');
  const queryKey = ['research-properties', organizationId, user?.id];
  const properties = useQuery({ queryKey: [...queryKey, offset], queryFn: () => propertyIntakeApi.list(offset), enabled: !!user && !isDemo });

  useEffect(() => {
    revision.current += 1;
    setFile(null); setPreview(null); setError(null); setImported(null); setPending(null); setDownloadNotice(null);
    setOffset(0);
    if (fileInput.current) fileInput.current.value = '';
    return () => { revision.current += 1; };
  }, [scope]);

  function chooseFile(next: File | null) {
    revision.current += 1;
    // A replacement retires the previous operation, including its busy state.
    // Late completions cannot clear or overwrite the replacement's state.
    setFile(next); setPreview(null); setImported(null); setError(null); setPending(null);
    if (next && next.size > 1024 * 1024) setError('Choose a CSV no larger than 1 MiB.');
  }

  async function inspect() {
    if (!file || pending || file.size > 1024 * 1024) return;
    const request = ++revision.current;
    const expectedScope = scope;
    setPending('preview'); setPreview(null); setImported(null); setError(null);
    try {
      const result = await propertyIntakeApi.preview(file);
      if (request === revision.current && scopeRef.current === expectedScope) setPreview(result);
    } catch (cause) {
      if (request === revision.current && scopeRef.current === expectedScope) setError(cause instanceof Error ? cause.message : 'CSV preview failed. Retry your file.');
    } finally {
      if (request === revision.current && scopeRef.current === expectedScope) setPending(null);
    }
  }

  async function commit() {
    if (!file || !preview || !canWrite || pending || imported !== null || preview.summary.new === 0) return;
    const request = ++revision.current;
    const expectedScope = scope;
    setPending('commit'); setError(null);
    try {
      const result = await propertyIntakeApi.commit(file, preview.preview_fingerprint);
      if (request !== revision.current || scopeRef.current !== expectedScope) return;
      setPreview(result); setImported(result.imported);
      setOffset(0);
      await queryClient.invalidateQueries({ queryKey });
    } catch (cause) {
      if (request !== revision.current || scopeRef.current !== expectedScope) return;
      if (cause instanceof ApiError && cause.status === 409) {
        setPreview(null);
        setError('Your preview is out of date. Preview the same file again before importing.');
      } else setError(cause instanceof Error ? cause.message : 'Import failed. No success has been confirmed; retry or preview again.');
    } finally {
      if (request === revision.current && scopeRef.current === expectedScope) setPending(null);
    }
  }

  async function download(kind: 'template' | 'export') {
    if (pending) return;
    const expectedScope = scope;
    const request = ++revision.current;
    setPending('download'); setError(null); setDownloadNotice(null);
    try {
      const result = kind === 'template' ? await propertyIntakeApi.template() : await propertyIntakeApi.export(offset);
      if (request === revision.current && scopeRef.current === expectedScope) {
        saveDownload(result, kind === 'template' ? 'property-intake-template.csv' : 'research-properties.csv');
        if (kind === 'export') setDownloadNotice(`Exported current page${result.exportedCount == null ? '' : `: ${result.exportedCount} properties`}.${result.omittedCount == null ? ' Other pages are excluded.' : ` ${result.omittedCount} properties outside this page were excluded.`} Use the saved-properties page controls for additional exports.`);
      }
    } catch (cause) {
      if (request === revision.current && scopeRef.current === expectedScope) setError(cause instanceof Error ? cause.message : 'Download failed.');
    } finally {
      if (request === revision.current && scopeRef.current === expectedScope) setPending(null);
    }
  }

  return <Layout>
    <div className="space-y-6 min-w-0">
      <header className="space-y-2">
        <h2 className="text-xl font-semibold">Property intake</h2>
        <p className="text-sm text-muted-foreground">Import a property research list without creating deals or changing underwriting. These records are unreviewed, not verified listings or seller-intent signals.</p>
        <div className="flex flex-wrap gap-4"><Link to="/inbox" className="text-sm underline">Back to Deal Inbox</Link><Link to="/property-buy-box" className="text-sm underline">Set property buy box</Link><Link to="/property-review" className="text-sm underline">View review queue</Link></div>
      </header>
      {isDemo ? <p role="status" className="rounded border p-4">The public demo is read-only. Sign in to a private workspace to use property intake.</p> : <>
        <section aria-label="Import property CSV" className="rounded border p-4 space-y-4">
          <p className="text-sm">Use UTF-8 CSV with a header row, up to 500 property rows and 1 MiB. Address, city and state are required; parcel IDs also need county. Missing evidence stays unknown. Duplicate and conflicting rows will not overwrite saved properties.</p>
          <div className="flex flex-wrap gap-2">
            <button className={buttonClass} onClick={() => void download('template')} disabled={!!pending}>Download CSV template</button>
            <button className={buttonClass} onClick={() => void download('export')} disabled={!!pending || properties.isLoading || properties.isError}>Export properties CSV</button>
          </div>
          <p className="text-xs text-muted-foreground">Export downloads the current saved-properties page, up to 100 records, including source references. Use the page controls below for additional properties.</p>
          <label className="block text-sm font-medium" htmlFor="property-csv">Property CSV</label>
          <input ref={fileInput} id="property-csv" type="file" accept=".csv,text/csv" className="block max-w-full text-sm" disabled={!!pending} onChange={event => chooseFile(event.target.files?.[0] ?? null)} />
          {file && <p className="text-sm break-all">Selected: {file.name}</p>}
          <div className="flex flex-wrap gap-2">
            <button className={buttonClass} disabled={!file || !!pending || file.size > 1024 * 1024} onClick={() => void inspect()}>{pending === 'preview' ? 'Previewing…' : 'Preview CSV'}</button>
            <button className={buttonClass} disabled={!preview || !canWrite || !!pending || imported !== null || preview.summary.new === 0} onClick={() => void commit()}>{pending === 'commit' ? 'Importing…' : `Import ${preview?.summary.new ?? 0} new properties`}</button>
          </div>
          {!canWrite && <p className="text-sm">You have read-only access. You can preview a file; ask an administrator for editor access to import it.</p>}
          {error && <p role="alert" className="text-sm text-destructive break-words">{error}</p>}
          {downloadNotice && <p role="status" className="text-sm">{downloadNotice}</p>}
          {imported !== null && <p role="status" className="text-sm">Imported {imported} new properties. Existing properties were not changed.</p>}
          {imported !== null && preview && <p className="text-sm">Skipped {preview.summary.duplicate} duplicate, {preview.summary.conflict} conflict and {preview.summary.invalid} invalid rows.</p>}
        </section>

        {preview && <section aria-label="CSV preview" className="space-y-3 min-w-0">
          <h3 className="font-semibold">CSV preview</h3>
          <p className="text-sm">New: {preview.summary.new} · Duplicate: {preview.summary.duplicate} · Conflict: {preview.summary.conflict} · Invalid: {preview.summary.invalid}</p>
          <p className="text-sm text-muted-foreground">Only new rows are imported. Preview does not save records. Errors and conflicts require correction in your CSV; saved properties are never silently updated.</p>
          <div className="overflow-x-auto rounded border">
            <table className="w-full text-sm">
              <caption className="sr-only">CSV row validation results</caption>
              <thead><tr><th className="p-3 text-left">Row</th><th className="p-3 text-left">Status</th><th className="p-3 text-left">Property</th><th className="p-3 text-left">Details</th></tr></thead>
              <tbody>{preview.rows.map(row => <tr className="border-t align-top" key={row.row_number}>
                <th className="p-3 whitespace-nowrap text-left font-normal">Row {row.row_number}</th>
                <td className="p-3">{labels[row.status]}</td>
                <td className="p-3 min-w-40 break-words">{row.property ? `${row.property.address ?? 'Missing address'}, ${row.property.city ?? ''} ${row.property.state ?? ''}` : 'Unable to read property'}</td>
                <td className="p-3 min-w-48 break-words">{row.messages.length ? row.messages.join(' ') : 'Ready to import as unreviewed research.'}</td>
              </tr>)}</tbody>
            </table>
          </div>
        </section>}

        <section aria-label="Saved research properties" className="space-y-3">
          <h3 className="font-semibold">Saved research properties</h3>
          {properties.isLoading ? <p role="status">Loading properties…</p> : properties.isError ? <div><p role="alert">Could not load saved properties.</p><button className={buttonClass} onClick={() => void properties.refetch()}>Retry properties</button></div> : !properties.data?.items.length ? <p className="text-sm text-muted-foreground">No research properties saved yet. Preview your CSV to get started.</p> : <>
            <p className="text-sm">Showing {offset + 1}–{offset + properties.data.items.length} saved research properties{properties.data.has_more ? '; more properties available.' : '.'}</p>
            <ul className="grid gap-3 md:grid-cols-2">{properties.data.items.map(property => <li key={property.id} className="rounded border p-4 space-y-1 text-sm break-words min-w-0">
              <h4 className="font-medium">{property.address}</h4>
              <Link className="inline-block underline" to={`/property-evidence/${encodeURIComponent(property.id)}`}>View evidence</Link><Link className="inline-block underline ml-3" to={`/property-brief/${encodeURIComponent(property.id)}`}>View brief</Link>
              <p>{property.city}, {property.state} {property.zip_code ?? ''}</p>
              <p>Units: {property.unit_count ?? 'Unknown'} · County: {property.county ?? 'Unknown'}</p>
              <p>Parcel: {property.parcel_id ?? 'Unknown'} · Owner of record: {property.owner_of_record ?? 'Unknown'}</p>
              <p>Source: {property.source_name ?? 'Not provided'}{property.source_record_id ? ` · Record: ${property.source_record_id}` : ''}</p>
              <p>Reference: {property.source_reference ?? 'Not provided'} · Checked: {property.checked_date ?? 'Not provided'}</p>
              <p className="text-muted-foreground">Unreviewed · Not independently verified</p>
            </li>)}</ul>
          </>}
          {!properties.isError && !properties.isLoading && <div className="flex flex-wrap gap-2">
            <button className={buttonClass} disabled={offset === 0 || !!pending} onClick={() => setOffset(Math.max(0, offset - 100))}>Previous properties</button>
            <button className={buttonClass} disabled={!properties.data?.has_more || properties.data.next_offset == null || !!pending} onClick={() => setOffset(properties.data?.next_offset ?? offset)}>Next properties</button>
          </div>}
        </section>
      </>}
    </div>
  </Layout>;
}
