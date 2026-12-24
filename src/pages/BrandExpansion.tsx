import { useMemo, useState } from 'react';
import { ArrowRight, Building, Map, Radar, RefreshCw, Store } from 'lucide-react';
import { Link } from 'react-router-dom';

import { Layout } from '@/components/Layout';
import { ErrorState, LoadingState } from '@/components/DataStates';
import { ImportedDataEmptyState } from '@/components/ImportedDataEmptyState';
import { Button } from '@/components/ui/button';
import { useBrandExpansion } from '@/hooks/usePermitBrandMatches';
import { cn } from '@/lib/utils';
import type { BrandExpansionSummary, BrandSignalCohort } from '@/types/brand';

const windows = [90, 180, 365] as const;
const cohorts = {
  national_retail: {
    label: 'National retail',
    heading: 'Retail Expansion',
    icon: Store,
    signalLabel: 'Retail signals',
    emptyTitle: 'No retail expansion signals',
    emptyDescription: 'No candidate or confirmed national retail signals match',
    sectionLabel: 'National retail expansion',
    categoryFallback: 'Retailer',
  },
  major_builder: {
    label: 'Major builders',
    heading: 'Major Builder Activity',
    icon: Building,
    signalLabel: 'Builder signals',
    emptyTitle: 'No major builder signals found',
    emptyDescription: 'No candidate or confirmed major builder signals match',
    sectionLabel: 'Major builder activity',
    categoryFallback: 'Builder',
  },
} satisfies Record<BrandSignalCohort, {
  label: string;
  heading: string;
  icon: typeof Store;
  signalLabel: string;
  emptyTitle: string;
  emptyDescription: string;
  sectionLabel: string;
  categoryFallback: string;
}>;

function marketLabel(city?: string | null, state?: string | null) {
  return [city, state].filter(Boolean).join(', ') || 'Location pending';
}

function parcelMapHref(row: BrandExpansionSummary) {
  const state = row.markets.find((market) => /^[A-Z]{2}$/.test((market.state || '').toUpperCase()))?.state?.toUpperCase();
  return state ? `/map?state=${encodeURIComponent(state)}` : '/map';
}

export default function BrandExpansion() {
  const [days, setDays] = useState<number>(180);
  const [cohort, setCohort] = useState<BrandSignalCohort>('national_retail');
  const { data, isLoading, isFetching, error, refetch } = useBrandExpansion(days, cohort);
  const cohortConfig = cohorts[cohort];
  const HeadingIcon = cohortConfig.icon;
  const rows = useMemo(() => data ?? [], [data]);
  const totals = useMemo(() => rows.reduce((result, row) => ({
    signals: result.signals + row.signal_count,
    planning: result.planning + row.planning_count,
    early: result.early + row.pre_approval_count,
    approved: result.approved + row.approved_count,
    parcels: result.parcels + row.parcel_candidate_count,
  }), { signals: 0, planning: 0, early: 0, approved: 0, parcels: 0 }), [rows]);

  return (
    <Layout>
      <main className="mx-auto w-full max-w-[1500px] p-4 pb-16 md:p-6">
        <header className="flex flex-col justify-between gap-3 border-b-2 border-foreground pb-4 lg:flex-row lg:items-end">
          <div>
            <div className="flex items-center gap-2">
              <HeadingIcon className="h-5 w-5" />
              {import.meta.env.VITE_COMMERCIAL_EVENTS_ENABLED === "true" && <Link to="/commercial-radar" className="text-sm underline">Commercial evidence radar</Link>}
              <h1 className="font-display text-xl font-semibold">{cohortConfig.heading}</h1>
            </div>
            <p className="mt-1 text-xs text-muted-foreground">
              Planning and permit activity ranked with nearby acquisition candidates
            </p>
          </div>
          <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
            <div className="grid h-9 grid-cols-2 border border-foreground" role="group" aria-label="Signal cohort">
              {(Object.entries(cohorts) as [BrandSignalCohort, typeof cohorts[BrandSignalCohort]][]).map(([value, config]) => {
                const Icon = config.icon;
                return (
                  <button
                    key={value}
                    type="button"
                    aria-pressed={cohort === value}
                    onClick={() => setCohort(value)}
                    className={cn(
                      'inline-flex min-w-0 items-center justify-center gap-1.5 border-r border-foreground px-2 text-[10px] font-semibold last:border-r-0 sm:px-3',
                      cohort === value ? 'bg-foreground text-background' : 'bg-card hover:bg-secondary',
                    )}
                  >
                    <Icon className="h-3.5 w-3.5 shrink-0" />
                    <span className="whitespace-nowrap">{config.label}</span>
                  </button>
                );
              })}
            </div>
            <div className="flex h-8 border border-foreground" role="group" aria-label="Signal window">
              {windows.map((window) => (
                <button
                  key={window}
                  type="button"
                  onClick={() => setDays(window)}
                  className={cn(
                    'border-r border-foreground px-3 text-[10px] font-semibold last:border-r-0',
                    days === window ? 'bg-foreground text-background' : 'bg-card hover:bg-secondary',
                  )}
                >
                  {window}d
                </button>
              ))}
            </div>
            <Button variant="outline" size="sm" onClick={() => refetch()} disabled={isFetching}>
              <RefreshCw className={cn('h-3.5 w-3.5', isFetching && 'animate-spin')} />
              Refresh
            </Button>
          </div>
        </header>

        {isLoading && <LoadingState message={`Ranking ${cohortConfig.heading.toLowerCase()} signals...`} />}
        {error && <ErrorState message={`${cohortConfig.heading} intelligence could not be loaded.`} onRetry={() => refetch()} />}
        {!isLoading && !error && rows.length === 0 && (
          <ImportedDataEmptyState
            recordTypes={['permit', 'planning']}
            recordLabel="permit or planning"
            title={cohortConfig.emptyTitle}
            description={`${cohortConfig.emptyDescription} the last ${days} days in this organization's imported records.`}
            action={<Button asChild variant="outline" size="sm"><Link to={`/permit-review?status=all&cohort=${cohort}`}>Open permit review<ArrowRight className="h-3.5 w-3.5" /></Link></Button>}
          />
        )}

        {!isLoading && !error && rows.length > 0 && (
          <>
            <section className="grid grid-cols-2 border-b-2 border-foreground sm:grid-cols-5" aria-label="Expansion totals">
              <Metric label={cohortConfig.signalLabel} value={totals.signals} />
              <Metric label="Planning · earlier stage" value={totals.planning} tone="text-amber-700" />
              <Metric label="Pre-approval" value={totals.early} tone="text-destructive" />
              <Metric label="Approved" value={totals.approved} />
              <Metric label="Parcel candidates" value={totals.parcels} />
            </section>

            <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 border-b px-1 py-2 text-[10px] text-muted-foreground">
              <span>Activity may include alterations or signage; no verified new opening is implied.</span>
              <span>Parcel candidates are not verified listings</span>
            </div>

            <section className="divide-y-2 divide-foreground border-b-2 border-foreground" aria-label={cohortConfig.sectionLabel}>
              {rows.map((row, index) => (
                <article key={row.brand.id} className="grid gap-3 bg-card px-3 py-4 lg:grid-cols-[42px_1.1fr_1.4fr_180px] lg:items-center lg:px-4">
                  <span className="text-lg font-semibold tabular-nums text-muted-foreground">{String(index + 1).padStart(2, '0')}</span>
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-baseline gap-x-2">
                      <h2 className="text-sm font-semibold">{row.brand.name}</h2>
                      <span className="text-[10px] text-muted-foreground">{row.brand.category || cohortConfig.categoryFallback}</span>
                    </div>
                    <p className="mt-1 text-[10px] text-muted-foreground">
                      {row.market_count} market{row.market_count === 1 ? '' : 's'} · {Math.round(row.average_confidence * 100)}% mean company-name match confidence · latest {new Date(row.latest_signal_at).toLocaleDateString()}
                    </p>
                    <div className="mt-2 flex flex-wrap gap-x-3 gap-y-1 text-xs">
                      {row.planning_count > 0 ? (
                        <Link
                          to={`/planning?brand_id=${row.brand.id}`}
                          aria-label={`${row.planning_count} planning signals, earlier stage`}
                          className="hover:underline"
                        >
                          <strong className="text-amber-700">{row.planning_count}</strong> planning · earlier stage
                        </Link>
                      ) : (
                        <span aria-label="0 planning signals, earlier stage">
                          <strong className="text-amber-700">0</strong> planning · earlier stage
                        </span>
                      )}
                      <span><strong className="text-destructive">{row.pre_approval_count}</strong> early</span>
                      <span><strong>{row.approved_count}</strong> approved</span>
                      <span><strong>{row.parcel_candidate_count}</strong> parcels</span>
                    </div>
                  </div>

                  <div className="min-w-0">
                    <p className="section-label">Leading markets</p>
                    <div className="mt-2 flex flex-wrap gap-1.5">
                      {row.markets.map((market) => (
                        <span key={`${market.city}-${market.state}`} className="border border-border bg-background px-2 py-1 text-[10px]">
                          {marketLabel(market.city, market.state)} · {market.signal_count} signals · {market.planning_count} planning
                        </span>
                      ))}
                    </div>
                  </div>

                  <div className="flex gap-2 lg:flex-col">
                    <Link to={`/permit-review?status=all&cohort=${cohort}&brand_id=${row.brand.id}`} className="inline-flex h-8 flex-1 items-center justify-center gap-1.5 border border-foreground px-2 text-[10px] font-semibold hover:bg-secondary">
                      <Radar className="h-3.5 w-3.5" /> Signals <ArrowRight className="h-3 w-3" />
                    </Link>
                    <Link to={parcelMapHref(row)} className="inline-flex h-8 flex-1 items-center justify-center gap-1.5 bg-foreground px-2 text-[10px] font-semibold text-background">
                      <Map className="h-3.5 w-3.5" /> Parcel map
                    </Link>
                  </div>
                </article>
              ))}
            </section>
          </>
        )}
      </main>
    </Layout>
  );
}

function Metric({ label, value, tone }: { label: string; value: number; tone?: string }) {
  return (
    <div className="border-b border-r border-foreground px-3 py-4 even:border-r-0 sm:border-b-0 sm:border-r sm:last:border-r-0">
      <p className="text-[10px] text-muted-foreground">{label}</p>
      <p className={cn('mt-1 text-2xl font-semibold tabular-nums', tone)}>{value.toLocaleString()}</p>
    </div>
  );
}
