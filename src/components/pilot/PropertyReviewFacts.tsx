import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { propertyEvidenceApi } from '@/api/propertyEvidence';
import type { PropertyFitStatus } from '@/api/propertyBuyBox';

const labels: Record<PropertyFitStatus, string> = {
  fit: 'Fits stated criteria', excluded: 'Outside stated criteria',
  unknown: 'Fit unknown', not_configured: 'Buying criteria not set',
};

/** Deliberately loads one server assessment on demand, never joins unrelated list pages. */
export function PropertyReviewFacts({ propertyId, scope }: { propertyId: string; scope: string }) {
  const [open, setOpen] = useState(false);
  const facts = useQuery({
    queryKey: ['guided-property-facts', scope, propertyId],
    queryFn: () => propertyEvidenceApi.get(propertyId), enabled: open,
    retry: false, refetchOnWindowFocus: false, refetchOnReconnect: false,
  });
  return <details className="rounded border bg-muted/20 p-3" onToggle={event => setOpen(event.currentTarget.open)}>
    <summary className="cursor-pointer text-sm font-medium">Fit and missing facts</summary>
    <div className="mt-3 space-y-2 text-sm">
      {facts.isFetching && <p role="status">Loading recorded fit and facts…</p>}
      {facts.isError && <div className="space-y-2"><p role="alert">Could not load fit and facts. No assessment is shown.</p><button type="button" className="rounded border px-3 py-2" onClick={() => void facts.refetch()}>Retry fit and facts</button></div>}
      {facts.data && !facts.isError && !facts.isFetching && <>
        <p className="font-semibold">{labels[facts.data.recorded_fit.status]}</p>
        {facts.data.buy_box ? <p className="text-xs text-muted-foreground">{facts.data.buy_box.name} · criteria version {facts.data.recorded_fit.buy_box_version}</p> : <Link className="underline" to="/property-buy-box">Set buying criteria</Link>}
        <ul className="space-y-1">{facts.data.recorded_fit.checks.map(check => <li key={check.criterion}>{check.explanation}</li>)}</ul>
        <p>Missing facts: {facts.data.facts.filter(fact => fact.status === 'missing').map(fact => fact.label).join(', ') || 'None recorded as missing'}</p>
        <p>Conflicting facts: {facts.data.facts.filter(fact => fact.status === 'conflict').map(fact => fact.label).join(', ') || 'None recorded as conflicting'}</p>
        <p className="text-xs text-muted-foreground">Fit compares recorded facts with saved criteria. Sources and property matches still need your review; this is not an investment recommendation.</p>
      </>}
    </div>
  </details>;
}
