import { useId, useState, type ReactNode } from 'react';
import { useQuery } from '@tanstack/react-query';
import { ChevronLeft, ChevronRight, Copy, RefreshCw } from 'lucide-react';
import { permitActivityScoresApi, permitActivityStates, type PermitActivityScore, type PermitActivityScoreResponse } from '@/api/permitActivityScores';
import { useAuth } from '@/contexts/AuthContext';
import { Button } from '@/components/ui/button';
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from '@/components/ui/tooltip';

const unknown = '__unknown__';
const limitations = 'Public records only. Retained workspace inventory, not a complete city inventory or peer ranking. Filings may include licenses or alterations; not unique projects or openings. Not investment quality, appreciation, market momentum or expected returns. Capture windows and source mix can change this score without market change. Undated and future-dated filings are excluded from the denominator. Missing dates or geography mean unavailable, not zero.';
const count = (value: number) => value.toLocaleString('en-US');
const areaLabel = (item: PermitActivityScore) => `${item.jurisdiction === unknown ? 'Unknown jurisdiction' : item.jurisdiction}, ${item.state === unknown ? 'Unknown state' : item.state}`;
const scoreLabel = (item: PermitActivityScore) => item.score === null
  ? item.status === 'unknown_geography' ? 'Unavailable: unknown geography' : 'Unavailable: missing filing dates'
  : item.score === 0 && item.recent > 0 ? '<0.1 / 100' : `${item.score} / 100`;
const date = new Intl.DateTimeFormat('en-US', { year: 'numeric', month: 'short', day: 'numeric', timeZone: 'UTC' });

function IconButton({ label, children, onClick, disabled = false }: {
  label: string; children: ReactNode; onClick: () => void; disabled?: boolean;
}) {
  return <Tooltip><TooltipTrigger asChild>
    <Button type="button" variant="outline" size="icon" className="h-9 w-9 shrink-0" aria-label={label}
      disabled={disabled} onClick={onClick}>{children}</Button>
  </TooltipTrigger><TooltipContent className="max-w-64 break-words [overflow-wrap:anywhere]">{label}</TooltipContent></Tooltip>;
}

function ScoreRow({ item, report }: { item: PermitActivityScore; report: PermitActivityScoreResponse }) {
  const [copyStatus, setCopyStatus] = useState('');
  const [copying, setCopying] = useState(false);
  const area = areaLabel(item);
  async function copySummary() {
    setCopying(true);
    setCopyStatus('');
    try {
      await navigator.clipboard.writeText([
        area,
        `Measured at: ${report.measured_at} (query time, not publisher freshness).`,
        `Filing window: ${report.window_start} to ${report.measured_at} (${report.window_days} days, inclusive).`,
        `Records: ${item.total} total; ${item.recent} recent; ${item.dated} dated; ${item.undated} undated; ${item.future_dated} future-dated.`,
        `Permit recency score: ${scoreLabel(item)}.`,
        limitations,
      ].join('\n'));
      setCopyStatus('Summary copied.');
    } catch {
      setCopyStatus('Clipboard unavailable. Summary was not copied.');
    } finally {
      setCopying(false);
    }
  }
  return <li className="grid min-w-0 grid-cols-[minmax(0,1fr)_auto] items-start gap-x-3 gap-y-2 py-3 md:grid-cols-[minmax(0,1fr)_minmax(0,1fr)_auto]">
    <div className="min-w-0 break-words [overflow-wrap:anywhere]">
      <h3 className="text-sm font-medium">{item.jurisdiction === unknown ? 'Unknown jurisdiction' : item.jurisdiction}</h3>
      <p className="mt-1 text-xs text-muted-foreground">{item.state === unknown ? 'Unknown state' : item.state}</p>
      <p className="mt-1 text-xs tabular-nums text-muted-foreground">{count(item.total)} total | {count(item.undated)} undated | {count(item.future_dated)} future-dated</p>
    </div>
    <div className="col-start-1 row-start-2 min-w-0 break-words md:col-start-2 md:row-start-1">
      <p className="text-xs text-muted-foreground">Permit recency score</p>
      <p className="mt-1 text-sm font-medium tabular-nums">{scoreLabel(item)}</p>
      <p className="mt-1 text-xs tabular-nums">{count(item.recent)} recent / {count(item.dated)} dated</p>
    </div>
    <div className="col-start-2 row-start-1 md:col-start-3">
      <IconButton label={`Copy permit recency summary for ${area}`} disabled={copying} onClick={() => void copySummary()}>
        <Copy aria-hidden="true" className="h-4 w-4" />
      </IconButton>
    </div>
    {copyStatus && <p role="status" className="col-span-full min-w-0 break-words text-xs text-muted-foreground">{copyStatus}</p>}
  </li>;
}

function ScopedScores({ organizationId, userId, role }: { organizationId: string; userId: string; role: string }) {
  const id = useId();
  const [state, setState] = useState('');
  const [offset, setOffset] = useState(0);
  const { data, error, isPending, isFetching, refetch } = useQuery({
    queryKey: ['permit-activity-scores', organizationId, userId, role, state, offset],
    queryFn: () => permitActivityScoresApi.get({ state, offset }),
    placeholderData: () => undefined,
    gcTime: 0,
    staleTime: 0,
    retry: false,
    refetchInterval: 60_000,
    refetchIntervalInBackground: false,
  });
  const regions = useQuery({
    queryKey: ['permit-activity-regions', organizationId, userId, role],
    queryFn: () => permitActivityScoresApi.regions(),
    placeholderData: () => undefined, gcTime: 0, staleTime: 0, retry: false,
    refetchInterval: 60_000, refetchIntervalInBackground: false,
  });
  const inventory = !regions.isFetching && !regions.error ? regions.data : undefined;
  // Never leave rows or copy outcomes visible during revalidation or an error.
  const report = !isFetching && !error ? data : undefined;
  return <>
    <div className="mt-4 min-w-0 border-y py-3" aria-label="Measured permit regions">
      {regions.error ? <div role="alert" className="text-sm">
        <p>Permit region summary could not be loaded.</p>
        <Button type="button" variant="outline" size="sm" className="mt-2" aria-label="Retry permit regions" onClick={() => void regions.refetch()}>Retry</Button>
      </div> : !inventory ? <p role="status" className="text-sm text-muted-foreground">Loading permit regions...</p> : <>
        <h3 className="text-sm font-medium">All regions: {count(inventory.total_records)} records | {count(inventory.total_jurisdictions)} jurisdictions</h3>
        <p className="mt-1 text-xs text-muted-foreground">Measured {date.format(new Date(inventory.measured_at))} (query time, not publisher freshness). Includes unlocated and undated records; excludes context-only evidence. Not complete regional coverage.</p>
        {inventory.regions.length === 0 ? <p className="mt-2 text-sm">No stored permit regions.</p> : <dl className="mt-2 grid gap-x-6 sm:grid-cols-2 lg:grid-cols-3">
          {inventory.regions.map(region => <div key={region.state} className="flex min-w-0 flex-wrap items-baseline justify-between gap-2 border-b py-2 text-xs">
            <dt><button type="button" aria-pressed={state === region.state} className="min-h-9 min-w-9 text-left underline underline-offset-4" onClick={() => { setState(region.state); setOffset(0); }}>{region.state === unknown ? 'Unknown state' : permitActivityStates.find(([code]) => code === region.state)?.[1] ?? region.state}</button></dt>
            <dd className="tabular-nums text-muted-foreground">{count(region.total)} records | {count(region.jurisdictions)} jurisdictions</dd>
          </div>)}
        </dl>}
      </>}
    </div>
    <div className="mt-3 flex min-w-0 flex-wrap items-center gap-2">
      <label htmlFor={`${id}-state`} className="text-xs text-muted-foreground">State</label>
      <select id={`${id}-state`} value={state} onChange={event => { setState(event.target.value); setOffset(0); }}
        className="h-9 min-w-0 max-w-full flex-1 rounded-md border bg-background px-2 text-sm sm:flex-none">
        <option value="">All states</option>
        {permitActivityStates.map(([code, name]) => <option key={code} value={code}>{name} ({code})</option>)}
        <option value={unknown}>Unknown state</option>
      </select>
      <IconButton label="Refresh permit activity scores" disabled={isFetching || regions.isFetching} onClick={() => { void refetch(); void regions.refetch(); }}>
        <RefreshCw aria-hidden="true" className={`h-4 w-4 ${isFetching ? 'animate-spin' : ''}`} />
      </IconButton>
    </div>
    {error ? <div role="alert" className="mt-4 text-sm">
      <p>Permit activity scores could not be loaded.</p>
      <Button type="button" variant="outline" size="sm" className="mt-2" disabled={isFetching} onClick={() => void refetch()} aria-label="Retry permit activity scores">
        <RefreshCw aria-hidden="true" className="mr-2 h-4 w-4" />Retry
      </Button>
    </div> : isPending || isFetching ? <p role="status" className="py-4 text-sm text-muted-foreground">Loading permit activity...</p> : null}
    {report && <div className="mt-3 min-w-0">
      <p className="break-words text-xs text-muted-foreground [overflow-wrap:anywhere]">Measured {date.format(new Date(report.measured_at))} (query time, not publisher freshness). Filing window: {date.format(new Date(report.window_start))} to {date.format(new Date(report.measured_at))}, {report.window_days} days inclusive, UTC.</p>
      {report.items.length === 0 ? <p role="status" className="py-4 text-sm text-muted-foreground">No stored permit records for this selection.</p>
        : <ul aria-label="Measured jurisdictions" className="mt-2 divide-y border-y">
          {report.items.map(item => <ScoreRow key={JSON.stringify([state, offset, item.state, item.jurisdiction])} item={item} report={report} />)}
        </ul>}
      <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
        <span className="text-xs tabular-nums text-muted-foreground">{report.items.length > 0
          ? `Jurisdictions ${count(report.offset + 1)}-${count(report.offset + report.items.length)}` : '0 jurisdictions'}</span>
        <nav aria-label="Permit activity pagination" className="flex shrink-0 gap-2">
          <IconButton label="Previous jurisdictions" disabled={report.previous_offset === null} onClick={() => setOffset(report.previous_offset!)}>
            <ChevronLeft aria-hidden="true" className="h-4 w-4" />
          </IconButton>
          <IconButton label="Next jurisdictions" disabled={report.next_offset === null} onClick={() => setOffset(report.next_offset!)}>
            <ChevronRight aria-hidden="true" className="h-4 w-4" />
          </IconButton>
        </nav>
      </div>
    </div>}
  </>;
}

export function PermitActivityScores() {
  const id = useId();
  const { organizationId, user, role, isAuthenticated, isLoading } = useAuth();
  const enabled = isAuthenticated && !isLoading && !!organizationId && !!user?.id && ['admin', 'editor', 'viewer'].includes(role ?? '');
  return <section aria-labelledby={`${id}-title`} className="min-w-0 py-5">
    <h2 id={`${id}-title`} className="text-base font-semibold">Permit activity</h2>
    <p className="mt-2 text-xs text-muted-foreground">Permit recency score = recent / dated filings x 100, rounded to one decimal. Not investment quality, appreciation or market momentum.</p>
    <p className="mt-1 text-xs text-muted-foreground">Retained workspace records, not complete city coverage or unique projects. Undated and future-dated filings are excluded; missing dates or geography are unavailable, not zero.</p>
    <TooltipProvider>
      {isLoading ? <p role="status" className="py-4 text-sm text-muted-foreground">Loading session...</p>
        : !enabled ? <p role="status" className="py-4 text-sm text-muted-foreground">Sign in to a workspace to view permit activity.</p>
          : <ScopedScores key={JSON.stringify([organizationId, user.id, role])} organizationId={organizationId} userId={user.id} role={role} />}
    </TooltipProvider>
  </section>;
}
