import { useId, useState } from 'react';
import { useIsFetching, useQuery } from '@tanstack/react-query';
import { ChevronLeft, ChevronRight, RefreshCw } from 'lucide-react';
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

function Metric({ label, value, percent = false }: { label: string; value: number | null; percent?: boolean }) {
  return <div className="min-w-0">
    <dt className="text-xs text-muted-foreground">{label}</dt>
    <dd className="mt-1 text-sm font-medium tabular-nums">{percent && value !== null && Number.isFinite(value) ? `${metric(value * 100)}%` : metric(value)}</dd>
  </div>;
}

function ResearchRank({ score, cohortSize }: { score: number | null; cohortSize: number }) {
  return <div className="flex flex-wrap items-center gap-x-4 gap-y-2 border-y py-3 text-sm">
    <span className="font-medium">Research score <span className="tabular-nums">{metric(score)}{score !== null && ' / 1'}</span></span>
    {score !== null && <meter className="h-3 w-28 shrink-0" min={0} max={1} value={score} aria-label="Research score" />}
    {score === null && <span className="text-xs text-muted-foreground">Insufficient aligned price and supply history</span>}
    <span className="text-xs text-muted-foreground">Cohort: {metric(cohortSize)} metros</span>
  </div>;
}

function ScopedResearch({ scope }: { scope: string }) {
  const id = useId();
  const [cbsa, setCbsa] = useState('');
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(0);
  const [revision, setRevision] = useState(0);
  const detailFetching = useIsFetching({ queryKey: ['investment-areas', scope] }) > 0;
  const catalogue = useQuery({
    queryKey: ['investment-area-metros', scope],
    queryFn: () => investmentAreasApi.metros(),
    retry: false, gcTime: 0, staleTime: 0, refetchInterval: false, placeholderData: () => undefined,
  });
  const available = !catalogue.error && !catalogue.isFetching ? catalogue.data : undefined;
  const matches = (available?.metros ?? []).filter(metro => `${metro.name} ${metro.cbsa}`.toLowerCase().includes(search.trim().toLowerCase()));
  const pageSize = 25;
  const pageIndex = Math.min(page, Math.max(0, Math.ceil(matches.length / pageSize) - 1));
  return <>
      <div className="mt-3 flex min-w-0 flex-wrap items-center gap-2">
        <label htmlFor={`${id}-metro`} className="text-xs text-muted-foreground">Metro</label>
        <select id={`${id}-metro`} value={available ? cbsa : ''} disabled={!available} onChange={event => setCbsa(event.target.value)}
          className="h-9 min-w-0 max-w-full flex-1 rounded-md border bg-background px-2 text-xs sm:flex-none sm:max-w-sm">
          <option value="">All research metros</option>
          {available?.metros.map(metro => <option key={metro.cbsa} value={metro.cbsa}>{metro.name} ({metro.cbsa})</option>)}
        </select>
        <TooltipProvider><Tooltip><TooltipTrigger asChild>
          <Button type="button" variant="outline" size="icon" className="h-9 w-9 shrink-0"
            aria-label="Refresh investment areas" disabled={catalogue.isFetching || detailFetching} onClick={() => { setRevision(value => value + 1); void catalogue.refetch(); }}>
            <RefreshCw aria-hidden="true" className={`h-4 w-4 ${catalogue.isFetching || detailFetching ? 'animate-spin' : ''}`} />
          </Button>
        </TooltipTrigger><TooltipContent>Refresh investment areas</TooltipContent></Tooltip></TooltipProvider>
      </div>
      {catalogue.error ? <div role="alert" className="mt-4 text-sm text-destructive">
        <p>Investment area research could not be loaded.</p>
        <Button type="button" variant="outline" size="sm" className="mt-2" onClick={() => void catalogue.refetch()}>Retry</Button>
      </div> : !available ? <p role="status" className="mt-4 text-sm text-muted-foreground">Loading metro research...</p> : <>
        <p className="mt-3 text-xs text-muted-foreground">Annual reference | {available.year} | Captured {dateLabel(available.captured_at)} | {available.model_version}</p>
        <p className="mt-1 text-xs text-muted-foreground">Public records. Newer releases are not checked here. Research rank is separate from permit recency; investment quality is unavailable.</p>
        {!cbsa ? <>
          <label className="mt-4 block text-xs text-muted-foreground">Search research metros
            <input type="search" value={search} onChange={event => { setSearch(event.target.value); setPage(0); }}
              className="mt-1 h-9 w-full rounded-md border bg-background px-3 text-sm sm:max-w-sm" />
          </label>
          <p className="mt-2 text-xs text-muted-foreground">Cohort: {metric(available.cohort_size)} metros. Unavailable scores have insufficient aligned price and supply history; context does not establish current permit coverage.</p>
          {matches.length === 0 ? <p role="status" className="py-4 text-sm">No research metros match this search.</p> : <ul aria-label="Research metros" className="mt-3 divide-y border-y">
            {matches.slice(pageIndex * pageSize, (pageIndex + 1) * pageSize).map(metro => <li key={metro.cbsa} className="flex min-w-0 flex-wrap items-center justify-between gap-2 py-3 text-sm">
              <button type="button" className="min-h-9 min-w-9 break-words text-left underline underline-offset-4" onClick={() => setCbsa(metro.cbsa)}>{metro.name} ({metro.cbsa})</button>
              <span className="text-xs tabular-nums text-muted-foreground">Research score: {metro.score === null ? 'Unavailable' : `${metric(metro.score)} / 1`}</span>
            </li>)}
          </ul>}
          <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
            <span className="text-xs text-muted-foreground">{matches.length ? `Metros ${pageIndex * pageSize + 1}-${Math.min((pageIndex + 1) * pageSize, matches.length)} of ${matches.length}` : '0 metros'}</span>
            <nav aria-label="Research metro pagination" className="flex gap-2">
              <Button variant="outline" size="icon" aria-label="Previous metros" title="Previous metros" disabled={pageIndex === 0} onClick={() => setPage(pageIndex - 1)}><ChevronLeft className="h-4 w-4" /></Button>
              <Button variant="outline" size="icon" aria-label="Next metros" title="Next metros" disabled={(pageIndex + 1) * pageSize >= matches.length} onClick={() => setPage(pageIndex + 1)}><ChevronRight className="h-4 w-4" /></Button>
            </nav>
          </div>
        </> : available.metros.some(metro => metro.cbsa === cbsa) ? <MetroDetail key={cbsa} cbsa={cbsa} scope={scope} revision={revision} /> : null}
      </>}
  </>;
}

function MetroDetail({ cbsa, scope, revision }: { cbsa: string; scope: string; revision: number }) {
  const { data: cached, error, isPending, isFetching, refetch } = useQuery({
    queryKey: ['investment-areas', scope, cbsa, revision], queryFn: () => investmentAreasApi.get(cbsa),
    retry: false, gcTime: 0, staleTime: 0, refetchInterval: false, placeholderData: () => undefined,
  });
  const data = !isFetching && !error ? cached : undefined;
  return error ? <div role="alert" className="mt-4 text-sm text-destructive">
          <p>{error instanceof ApiError && error.status === 503
            ? 'Investment area research is temporarily unavailable.'
            : 'Investment area research could not be loaded.'}</p>
          <Button type="button" variant="outline" size="sm" className="mt-2" disabled={isFetching} onClick={() => void refetch()}>Retry</Button>
        </div>
          : isPending || isFetching ? <p role="status" className="mt-4 text-sm text-muted-foreground">Loading metro research...</p>
            : data ? <div className="mt-4 space-y-4">
              <div>
                <h3 className="text-sm font-semibold">{data.market.name} <span className="font-normal text-muted-foreground">Metro / CBSA {data.market.cbsa}</span></h3>
                <p className="mt-1 text-xs text-muted-foreground">Annual reference | {data.year} | Captured {dateLabel(data.captured_at)} | {data.model_version}</p>
                <p className="mt-1 text-xs text-muted-foreground">Public records. Newer releases are not checked here.</p>
              </div>
              <ResearchRank score={data.market.score} cohortSize={data.cohort_size} />
              <dl className="grid grid-cols-2 gap-4 md:grid-cols-3">
                <Metric label="Momentum percentile" value={data.market.momentum_percentile} percent />
                <Metric label="Residential authorization percentile" value={data.market.supply_percentile} percent />
                <Metric label="Price momentum (2 yr)" value={data.market.price_momentum_2yr} percent />
                <Metric label="Residential authorization surge" value={data.market.supply_surge} />
                <Metric label="Population growth (1 yr)" value={data.market.population_growth_1yr} percent />
                <Metric label="Net migration per 1,000" value={data.market.net_migration_per_1000} />
              </dl>
              <div role="region" aria-label="Construction activity and competitive supply" className="border-y py-3">
                <h3 className="text-sm font-medium">Construction activity is not competitive-supply risk</h3>
                <p className="mt-1 text-xs text-muted-foreground">Residential authorizations describe recorded activity across residential unit types. They do not establish multifamily deliveries, cancellations or absorption. More construction may indicate growth and potential competing supply.</p>
                <p className="mt-1 text-xs text-muted-foreground">Competitive-supply risk: Not assessed. Legacy research rank retains its descriptive 70% price-momentum / 30% authorization-surge weights; it is not investment attractiveness.</p>
              </div>
              <div className="border-y py-3">
                <h3 className="text-sm font-medium">Investment quality unavailable</h3>
                <p className="mt-1 text-xs text-muted-foreground">Insufficient data. Missing: {data.investment_quality.missing.map(item => item.replace(/_/g, ' ')).join(', ') || 'Not specified'}.</p>
              </div>
              <details className="text-xs text-muted-foreground">
                <summary className="cursor-pointer font-medium text-foreground">Data and limitations</summary>
                <ul className="mt-2 space-y-3">{data.provenance.map((source, index) =>
                  <li key={`${source.period}-${index}`} className="min-w-0">
                    <span>{source.label}</span>
                    <p className="mt-1">Period: {source.period} | Captured {dateLabel(source.captured_at)}</p>
                  </li>)}</ul>
                <ul className="mt-3 list-disc space-y-1 pl-4">{data.limitations.map((limitation, index) => <li key={index}>{limitation}</li>)}</ul>
              </details>
            </div> : null;
}

export function InvestmentAreaPanel() {
  const id = useId();
  const { user, organizationId, role, isAuthenticated, isLoading } = useAuth();
  const enabled = isAuthenticated && !isLoading && !!organizationId && !!user?.id && ['admin', 'editor', 'viewer'].includes(role ?? '');
  const scope = JSON.stringify([organizationId, user?.id, role]);
  return <section aria-labelledby={`${id}-title`} className="min-w-0 py-5">
    <h2 id={`${id}-title`} className="text-base font-semibold">Investment areas</h2>
    <p className="mt-2 text-xs text-muted-foreground">Research only. This score is not an expected return or an investment recommendation.</p>
    {isLoading ? <p role="status" className="mt-4 text-sm text-muted-foreground">Loading session...</p>
      : !enabled ? <p className="mt-4 text-sm text-muted-foreground">Sign in to a workspace to view investment areas.</p>
        : <ScopedResearch key={scope} scope={scope} />}
  </section>;
}
