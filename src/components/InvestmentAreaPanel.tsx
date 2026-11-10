import { useId, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { ExternalLink, RefreshCw } from 'lucide-react';
import { ApiError } from '@/api/client';
import { investmentAreasApi } from '@/api/investmentAreas';
import { useAuth } from '@/contexts/AuthContext';
import { Button } from '@/components/ui/button';
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from '@/components/ui/tooltip';

const number = new Intl.NumberFormat('en-US', { maximumFractionDigits: 3 });

function metric(value: number | null) {
  return value === null || !Number.isFinite(value) ? 'Unavailable' : number.format(value);
}

function dateLabel(value: string | null) {
  if (!value) return 'Unknown';
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? 'Unknown' : date.toLocaleDateString('en-US', { timeZone: 'UTC' });
}

function primarySourceUrl(value: string) {
  try {
    const url = new URL(value);
    return url.protocol === 'https:' || url.protocol === 'http:' ? url.href : undefined;
  } catch {
    return undefined;
  }
}

function Metric({ label, value, percent = false }: { label: string; value: number | null; percent?: boolean }) {
  return <div className="min-w-0">
    <dt className="text-xs text-muted-foreground">{label}</dt>
    <dd className="mt-1 text-sm font-medium tabular-nums">{percent && value !== null && Number.isFinite(value) ? `${metric(value * 100)}%` : metric(value)}</dd>
  </div>;
}

function ResearchRank({ score, cohortSize }: { score: number | null; cohortSize: number }) {
  return <div className="flex flex-wrap items-center gap-x-4 gap-y-2 border-y py-3 text-sm">
    <span className="font-medium">Research score <span className="tabular-nums">{metric(score)} / 1</span></span>
    {score !== null && <meter className="h-3 w-28 shrink-0" min={0} max={1} value={score} aria-label="Research score" />}
    {score === null && <span className="text-xs text-muted-foreground">Insufficient aligned price and supply history</span>}
    <span className="text-xs text-muted-foreground">Cohort: {metric(cohortSize)} metros</span>
  </div>;
}

export function InvestmentAreaPanel() {
  const id = useId();
  const [cbsa, setCbsa] = useState('36100');
  const { user, organizationId, role, isAuthenticated, isLoading: authLoading } = useAuth();
  const enabled = isAuthenticated && !authLoading && !!organizationId;
  const { data, error, isPending, isFetching, refetch } = useQuery({
    queryKey: ['investment-areas', organizationId, user?.id, role, cbsa],
    queryFn: () => investmentAreasApi.get(cbsa),
    enabled,
    retry: false,
  });

  return <section aria-labelledby={`${id}-title`} className="min-w-0 py-5">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <h2 id={`${id}-title`} className="text-base font-semibold">Investment areas</h2>
      <div className="flex flex-wrap items-center gap-2">
        <label htmlFor={`${id}-metro`} className="text-xs text-muted-foreground">Metro</label>
        <select id={`${id}-metro`} value={cbsa} onChange={event => setCbsa(event.target.value)}
          className="h-9 max-w-full rounded-md border bg-background px-2 text-xs">
          <option value="36100">Ocala metro (36100)</option>
          <option value="45300">Tampa metro (45300)</option>
        </select>
        <TooltipProvider><Tooltip><TooltipTrigger asChild>
          <Button type="button" variant="outline" size="icon" className="h-9 w-9 shrink-0"
            aria-label="Refresh investment areas" disabled={!enabled || isFetching} onClick={() => void refetch()}>
            <RefreshCw aria-hidden="true" className={`h-4 w-4 ${isFetching ? 'animate-spin' : ''}`} />
          </Button>
        </TooltipTrigger><TooltipContent>Refresh investment areas</TooltipContent></Tooltip></TooltipProvider>
      </div>
    </div>
    <p className="mt-2 text-xs text-muted-foreground">Research only. This score is not an expected return or an investment recommendation.</p>
    {authLoading ? <p role="status" className="mt-4 text-sm text-muted-foreground">Loading session...</p>
      : !enabled ? <p className="mt-4 text-sm text-muted-foreground">Sign in to a workspace to view investment areas.</p>
        : error ? <div role="alert" className="mt-4 text-sm text-destructive">
          <p>{error instanceof ApiError && error.status === 503
            ? 'Investment area research is temporarily unavailable.'
            : 'Investment area research could not be loaded.'}</p>
          <Button type="button" variant="outline" size="sm" className="mt-2" disabled={isFetching} onClick={() => void refetch()}>Retry</Button>
        </div>
          : isPending ? <p role="status" className="mt-4 text-sm text-muted-foreground">Loading metro research...</p>
            : data ? <div className="mt-4 space-y-4">
              <div>
                <h3 className="text-sm font-semibold">{data.market.name} <span className="font-normal text-muted-foreground">Metro / CBSA {data.market.cbsa}</span></h3>
                <p className="mt-1 text-xs text-muted-foreground">Research | {data.year} | Captured {dateLabel(data.captured_at)} | {data.model_version}</p>
              </div>
              <ResearchRank score={data.market.score} cohortSize={data.cohort_size} />
              <dl className="grid grid-cols-2 gap-4 md:grid-cols-3">
                <Metric label="Momentum percentile" value={data.market.momentum_percentile} percent />
                <Metric label="Supply percentile" value={data.market.supply_percentile} percent />
                <Metric label="Price momentum (2 yr)" value={data.market.price_momentum_2yr} percent />
                <Metric label="Supply surge" value={data.market.supply_surge} />
                <Metric label="Population growth (1 yr)" value={data.market.population_growth_1yr} percent />
                <Metric label="Net migration per 1,000" value={data.market.net_migration_per_1000} />
              </dl>
              <div className="border-y py-3">
                <h3 className="text-sm font-medium">Investment quality unavailable</h3>
                <p className="mt-1 text-xs text-muted-foreground">Insufficient data. Missing: {data.investment_quality.missing.map(item => item.replace(/_/g, ' ')).join(', ') || 'Not specified'}.</p>
              </div>
              <div>
                <h3 className="text-sm font-medium">Local evidence</h3>
                <p className="mt-1 text-xs">{metric(data.local_evidence.records)} records | {metric(data.local_evidence.geocoded)} geocoded</p>
                <p className="mt-1 text-xs text-muted-foreground">{data.local_evidence.geography_match === 'declared_source_scope' ? 'Geography matched by declared source scope.' : 'Geography unmapped.'} Not a complete metro inventory. Source counts may overlap.</p>
                {data.local_evidence.sources.length === 0 ? <p className="mt-3 text-xs text-muted-foreground">No local source evidence available.</p>
                  : <ul className="mt-2 divide-y">{data.local_evidence.sources.map(source => <li key={source.key} className="flex flex-wrap justify-between gap-2 py-2 text-xs">
                    <div className="min-w-0 break-words"><span className="font-medium">{source.name}</span>{source.context_only && <span className="text-muted-foreground"> | Context only</span>}</div>
                    <span className="text-muted-foreground">{metric(source.records)} records | Collected {dateLabel(source.last_collected_at)}</span>
                  </li>)}</ul>}
              </div>
              {data.frontier.status !== 'disabled' && <div className="border-y py-3">
                <h3 className="text-sm font-medium">Frontier hotspots <span className="font-normal text-muted-foreground">Research locator</span></h3>
                {data.frontier.status === 'research' && data.frontier.hotspots && data.frontier.hotspots.length > 0 ? <>
                  <p className="mt-1 text-xs text-muted-foreground">Where filing is recent and accelerating in your evidence ({metric(data.frontier.evidence_points ?? null)} points, through {data.frontier.reference_year}). Not verified parcels.</p>
                  <ul className="mt-2 divide-y">{data.frontier.hotspots.slice(0, 6).map((spot, index) => <li key={index} className="flex flex-wrap justify-between gap-2 py-2 text-xs">
                    <span className="min-w-0 break-words font-medium">{spot.sample_address || `${spot.lat}, ${spot.lon}`}</span>
                    <span className="text-muted-foreground tabular-nums">{spot.acceleration}x accel | {spot.recent} recent vs {spot.prior} prior</span>
                  </li>)}</ul>
                </> : <p className="mt-1 text-xs text-muted-foreground">No accelerating hotspots in this workspace's geocoded permit evidence yet.</p>}
                <p className="mt-2 text-xs text-muted-foreground">{data.frontier.parcel_candidates.note}</p>
              </div>}
              <details className="text-xs text-muted-foreground">
                <summary className="cursor-pointer font-medium text-foreground">Primary sources and limitations</summary>
                <p className="mt-2 break-all">Snapshot: {data.snapshot_id}</p>
                <ul className="mt-2 space-y-3">{data.provenance.map((source, index) => {
                  const href = primarySourceUrl(source.url);
                  return <li key={`${source.sha256}-${index}`} className="min-w-0">
                    {href ? <a href={href} target="_blank" rel="noopener noreferrer" className="break-all text-primary underline underline-offset-4">{source.url}<ExternalLink aria-hidden="true" className="ml-1 inline h-3 w-3" /></a> : <span>Source link unavailable</span>}
                    <p className="mt-1">Period: {source.period} | Captured {dateLabel(source.captured_at)}</p>
                    <p className="mt-1 break-all">SHA-256: {source.sha256}</p>
                  </li>;
                })}</ul>
                <ul className="mt-3 list-disc space-y-1 pl-4">{data.limitations.map((limitation, index) => <li key={index}>{limitation}</li>)}</ul>
              </details>
            </div> : null}
  </section>;
}
