import { useQuery } from '@tanstack/react-query';
import { dealsApi } from '@/api/deals';
import { useAuth } from '@/contexts/AuthContext';

export function ScoreExplanationPanel({ dealId }: { dealId: string }) {
  const { user, organizationId } = useAuth();
  const query = useQuery({
    queryKey: ['deals', 'detail', dealId, 'rubric-explanation', organizationId, user?.id],
    queryFn: () => dealsApi.scoreExplanation(dealId),
    enabled: !!organizationId && !!user?.id,
    retry: false, staleTime: 0, gcTime: 0,
  });
  return <section aria-label="Recorded input rubric" className="rounded-xl border bg-card p-4 md:p-5">
    <h3 className="text-sm font-semibold">Recorded-input screening rubric</h3>
    <p className="mt-2 text-xs text-muted-foreground">Investment risk and economic attractiveness are not assessed. Missing inputs are unknown, not adverse investment evidence.</p>
    {query.isError ? <p role="status" className="mt-2 text-xs">Rubric inputs unavailable. <button className="underline" onClick={() => void query.refetch()}>Retry inputs</button></p>
      : query.data ? <>
        <p className="mt-2 text-sm">Legacy rubric: {query.data.legacy_score === null ? 'Not scored' : `${query.data.legacy_score}/100`}</p>
        <details className="mt-3 text-xs">
          <summary className="cursor-pointer">Inputs, completeness and methodology</summary>
          <p className="mt-2">Method: {query.data.methodology_version}. {query.data.meaning}</p>
          <p className="mt-2">Recorded fields: {query.data.recorded_completeness.present_fields.join(', ') || 'None'}</p>
          <p>Missing fields: {query.data.recorded_completeness.missing_fields.join(', ') || 'None'}</p>
          <p>Observed zero values: {query.data.recorded_completeness.observed_zero_fields.join(', ') || 'None'}</p>
          <p>Evidence status: recorded, not independently verified.</p>
          <ul className="mt-2 list-disc pl-4">{Object.entries(query.data.factors).map(([name, factor]) => <li key={name}>{name.replace(/_/g, ' ')}: up to {factor.max} points. {factor.description}</li>)}</ul>
        </details>
      </> : <p role="status" className="mt-2 text-xs">Loading rubric inputs…</p>}
  </section>;
}
