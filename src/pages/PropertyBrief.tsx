import { useEffect, useRef, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link, useParams } from 'react-router-dom';
import { ApiError } from '@/api/client';
import { propertyBriefApi, type PropertyBriefFormat } from '@/api/propertyBrief';
import { Layout } from '@/components/Layout';
import { useAuth } from '@/contexts/AuthContext';

const buttonClass = 'rounded border px-3 py-2 text-sm font-medium disabled:opacity-50 disabled:cursor-not-allowed';
const fitLabels = { fit: 'Fits stated criteria', excluded: 'Excluded by stated criteria', unknown: 'Unknown', not_configured: 'No saved buy box' };
const factLabels = { recorded: 'Recorded value', missing: 'Missing fact', conflict: 'Conflicting recorded values', incomplete: 'Incomplete evidence' };
const reviewLabels = { unreviewed: 'Unreviewed', saved: 'Saved', dismissed: 'Dismissed', follow_up: 'Follow-up' };
const warnings: Record<string, string> = {
  missing_reference: 'Source reference is missing.', missing_checked_date: 'Date checked is missing.',
  recheck_due: 'Source check is more than 90 days old; research recheck suggested, not proof of invalidity.',
  unconfirmed_match: 'Property match is unconfirmed.',
  imported_row_source_association: 'CSV row-level association, not field-level verification.',
  apparent_difference_check_as_of_and_property_match: 'Compare source dates and property matches; recency chooses no winner.',
  evidence_truncated: 'Retained evidence exceeds this view; conclusions may change.',
};
function Brief({ propertyId, scope }: { propertyId: string; scope: string }) {
  const mounted = useRef(true);
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; }; }, []);
  const [pending, setPending] = useState<'refresh' | PropertyBriefFormat | null>(null);
  const [stale, setStale] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const result = useQuery({ queryKey: ['property-brief', scope], queryFn: () => propertyBriefApi.get(propertyId), retry: false, refetchOnWindowFocus: false, refetchOnReconnect: false });
  const brief = !result.isError && !result.isLoading ? result.data : undefined;
  const canExport = !!brief && !pending && !stale && !result.isFetching;
  async function refresh() {
    if (pending) return;
    setPending('refresh'); setError(null); setNotice(null);
    try {
      const response = await result.refetch();
      if (!mounted.current) return;
      if (response.isError || !response.data) throw new Error('Could not refresh the brief. Export remains unavailable until a successful refresh.');
      setStale(false); setNotice('Brief refreshed. Review the new snapshot before exporting.');
    } catch (cause) {
      if (mounted.current) { setStale(true); setError(cause instanceof Error ? cause.message : 'Could not refresh the brief.'); }
    } finally { if (mounted.current) setPending(null); }
  }
  async function download(format: PropertyBriefFormat) {
    if (!brief || !canExport) return;
    setPending(format); setError(null); setNotice(null);
    try {
      const file = await propertyBriefApi.export(propertyId, brief.snapshot_fingerprint, format);
      if (!mounted.current) return;
      const url = URL.createObjectURL(file.blob), anchor = document.createElement('a');
      anchor.href = url; anchor.download = file.filename || `property-brief.${format === 'markdown' ? 'md' : 'json'}`; anchor.click(); URL.revokeObjectURL(url);
      setNotice(`Exported the displayed brief snapshot as ${format === 'markdown' ? 'Markdown' : 'JSON'}.`);
    } catch (cause) {
      if (!mounted.current) return;
      if (cause instanceof ApiError && cause.status === 409) {
        setStale(true); setError('The property brief changed before export. Refresh the brief, review the new snapshot and export again.');
      } else setError(cause instanceof Error ? cause.message : 'Could not export the brief.');
    } finally { if (mounted.current) setPending(null); }
  }
  return <>
    <div className="flex flex-wrap gap-2"><button className={buttonClass} disabled={!!pending || result.isFetching} onClick={() => void refresh()}>Refresh brief</button><button className={buttonClass} disabled={!canExport} onClick={() => void download('markdown')}>Export brief Markdown</button><button className={buttonClass} disabled={!canExport} onClick={() => void download('json')}>Export brief JSON</button></div>
    {error && <p role="alert" className="text-sm text-destructive">{error}</p>}{notice && <p role="status" className="text-sm">{notice}</p>}
    {stale && <p role="status" className="text-sm">The displayed snapshot is stale or unavailable for export. A successful explicit refresh is required.</p>}
    {result.isLoading ? <p role="status">Loading property brief…</p> : result.isError ? <p role="alert">Could not load property brief. Previously loaded content is hidden; use Refresh brief to retry.</p> : brief && <>
      <section aria-label="Brief snapshot" className="rounded border p-4 space-y-2"><h3 className="font-semibold">{brief.evidence.property.address}</h3><p>{brief.evidence.property.city}, {brief.evidence.property.state} {brief.evidence.property.zip_code ?? ''}</p><p className="text-sm">Units: {brief.evidence.property.unit_count ?? 'Unknown'} · County: {brief.evidence.property.county ?? 'Unknown'}</p><p className="text-sm">As-of date: {brief.evidence.as_of_date}</p><p className="text-xs text-muted-foreground">Current recorded evidence, criteria and review state read together; no historical known-then or independent verification claim.</p><details className="text-xs"><summary>Snapshot contract details</summary><p>Method: {brief.method}</p><p className="break-all">Snapshot: {brief.snapshot_fingerprint}</p><p>{brief.evidence.read_contract}</p><p className="break-all">Evidence snapshot: {brief.evidence.snapshot_fingerprint}</p></details></section>
      <section aria-label="Brief buy-box fit" className="rounded border p-4 space-y-2"><h3 className="font-semibold">Fit from imported facts</h3><p className="font-medium">{fitLabels[brief.evidence.recorded_fit.status]}</p>{brief.evidence.buy_box && <p>{brief.evidence.buy_box.name} · version {brief.evidence.buy_box.version}</p>}<p className="text-sm">Fit uses the original imported facts, not competing manual claims. A match is not an investment grade, and review status does not change underwriting.</p><ul className="list-disc pl-5 text-sm space-y-1">{brief.evidence.recorded_fit.checks.map(check => <li key={check.criterion}>{check.explanation}</li>)}</ul></section>
      <section aria-label="Brief review decision" className="rounded border p-4 space-y-2"><h3 className="font-semibold">Review decision</h3><p>Review status: {reviewLabels[brief.review.status]}</p><p>Follow-up date: {brief.review.follow_up_date ?? 'Not scheduled'}</p><p className="whitespace-pre-wrap">Review note: {brief.review.note ?? 'Not provided'}</p><p className="text-xs">Review version {brief.review.version} · This is a manual workflow decision, not completed contact or verified evidence.</p></section>
      <section aria-label="Brief next steps" className="rounded border p-4 space-y-3"><h3 className="font-semibold">Next research steps</h3><p className="text-sm">Deterministic suggestions from recorded gaps and review state. No task, outreach or reminder is automatically created.</p>{brief.next_steps.length ? <ol className="list-decimal pl-5 space-y-3">{brief.next_steps.map((step, index) => <li key={`${step.code}:${index}`}><p className="text-sm">{step.explanation}</p>{step.fact_key && <p className="text-xs">Related fact: {brief.evidence.facts.find(fact => fact.fact_key === step.fact_key)?.label ?? step.fact_key}</p>}{!!step.claim_ids.length && <p className="text-xs">Related sources: {step.claim_ids.length} recorded {step.claim_ids.length === 1 ? 'claim' : 'claims'}; see source history.</p>}</li>)}</ol> : <p>No additional recorded research steps in this snapshot. This does not establish complete diligence.</p>}</section>
      <section aria-label="Brief property facts" className="space-y-3"><h3 className="font-semibold">Facts, conflicts and missing information</h3>{!brief.evidence.coverage_complete && <p role="alert">Evidence is incomplete. Additional claims may change missing/conflict conclusions; this view cannot establish absence or no conflict.</p>}<div className="grid gap-3 lg:grid-cols-2">{brief.evidence.facts.map(fact => <article aria-label={fact.label} key={fact.fact_key} className="rounded border p-4 space-y-2 min-w-0"><h4 className="font-semibold">{fact.label}</h4><p>{factLabels[fact.status]}</p>{fact.values.length ? fact.values.map((group, index) => <div key={index}><p>Recorded value: {String(group.value)}</p><p className="text-xs">Sources: {group.claim_ids.length} associated {group.claim_ids.length === 1 ? 'claim' : 'claims'}. {group.claim_ids.slice(0, 3).map(id => brief.evidence.claims.find(claim => claim.id === id)?.source_name ?? (id.startsWith('import:') ? 'Imported CSV row' : 'Unnamed manual source')).join('; ')}{group.claim_ids.length > 3 ? '; additional sources in retained history.' : '.'}</p></div>) : <p className="text-sm">{fact.status === 'incomplete' ? 'No value is visible in this incomplete view.' : 'No recorded value is available.'}</p>}{fact.status === 'conflict' && <p className="text-sm">Apparent differences may reflect dates or uncertain matches. Recency does not resolve them automatically.</p>}{fact.warnings.map((warning, index) => <p className="text-sm text-muted-foreground" key={index}>{warnings[warning] ?? warning}</p>)}</article>)}</div></section>
      <section aria-label="Brief research coverage" className="grid gap-3 md:grid-cols-2">{(['development', 'financing'] as const).map(key => <article key={key} className="rounded border p-4 space-y-2"><h3 className="font-semibold">{key === 'development' ? 'Development evidence' : 'Financing evidence'}</h3><p>Not connected · Unknown</p><p className="text-sm">{brief.evidence.coverage[key].explanation}</p></article>)}</section>
      <section aria-label="Brief sources and history" className="rounded border p-4 space-y-3"><h3 className="font-semibold">Sources and retained history</h3><p className="text-sm">All evidence is unreviewed and not independently verified. Imported references are row-level associations. Source dates and match assertions are manual, not proof of currentness.</p><p className="text-sm">Active claims: {brief.evidence.summary.active_claim_count} · Withdrawn claims: {brief.evidence.summary.withdrawn_claim_count}. {brief.evidence.coverage_complete ? 'All retained claims are included.' : 'Claim coverage is incomplete.'}</p>{brief.evidence.claims.map(claim => <details key={claim.id} className="rounded border p-3 min-w-0"><summary className="cursor-pointer break-words">{brief.evidence.facts.find(fact => fact.fact_key === claim.fact_key)?.label ?? claim.fact_key}: {String(claim.value)} · {claim.withdrawn_at ? 'Withdrawn' : 'Active'} · {claim.source_name ?? 'Unnamed source'}</summary><div className="mt-3 space-y-2 text-sm"><p className="break-all">Evidence ID: {claim.id}</p><p>Origin: {claim.origin === 'csv_import' ? 'Imported CSV row association' : 'Manual claim'}</p><p>Source: {claim.source_name ?? 'Not provided'}</p><p className="whitespace-pre-wrap break-words">Reference: {claim.source_reference ?? 'Not provided'}</p><p>Checked: {claim.checked_date ?? 'Missing'} · Fact as of: {claim.as_of_date ?? 'Missing'}</p><p>Property match: {claim.property_match === 'analyst_asserted' ? 'Analyst asserted; not independently verified' : 'Unconfirmed'}</p><p>Recorded: {claim.created_at} · Actor: {claim.created_by ?? 'Unavailable'}</p>{claim.note && <p className="whitespace-pre-wrap">Note: {claim.note}</p>}{claim.warnings.map((warning, index) => <p key={index}>{warnings[warning] ?? warning}</p>)}{claim.withdrawn_at && <><p>Withdrawn: {claim.withdrawn_at} · Actor: {claim.withdrawn_by ?? 'Unavailable'}</p><p className="whitespace-pre-wrap">Withdrawal reason: {claim.withdrawal_reason ?? 'Unavailable'}</p><p>Original values and sources remain in history.</p></>}</div></details>)}{!brief.evidence.claims.length && <p>No visible evidence claims.</p>}</section>
    </>}
  </>;
}
export default function PropertyBrief() {
  const { propertyId = '' } = useParams<{ propertyId: string }>();
  const { user, organizationId, role, isDemo } = useAuth();
  const scope = JSON.stringify([user?.id, organizationId, role, isDemo, propertyId]);
  return <Layout><div className="p-4 md:p-6 pb-24 md:pb-6 space-y-6 min-w-0 break-words"><header className="space-y-2"><h2 className="text-xl font-semibold">Property brief</h2><p className="text-sm text-muted-foreground">A source-bearing research brief with recorded fit, competing evidence, missing facts and next steps. No investment verdict or underwriting change.</p><div className="flex flex-wrap gap-4 text-sm"><Link to="/property-intake" className="underline">Back to property intake</Link><Link to="/property-review" className="underline">View review queue</Link>{propertyId && <Link to={`/property-evidence/${encodeURIComponent(propertyId)}`} className="underline">Review property evidence</Link>}</div></header>{isDemo || !user || !propertyId ? <p role="status">Sign in to a private workspace and choose a property to view its brief.</p> : <Brief key={scope} propertyId={propertyId} scope={scope} />}</div></Layout>;
}
