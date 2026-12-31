import { useEffect, useRef, useState } from 'react';
import { Check, ArrowLeft, ArrowRight, Building2 } from 'lucide-react';
import { Link } from 'react-router-dom';
import { Layout } from '@/components/Layout';
import { usePilotSetup } from '@/hooks/usePilotSetup';

const primary = 'inline-flex min-h-11 items-center justify-center gap-2 rounded-md bg-primary px-4 py-2 text-sm font-medium text-primary-foreground hover:bg-primary/90 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 disabled:opacity-50';
const secondary = 'inline-flex min-h-11 items-center justify-center rounded-md border bg-background px-3 py-2 text-sm font-medium hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 disabled:opacity-50';
type Setup = ReturnType<typeof usePilotSetup>;

function SetupSteps({ setup }: { setup: Setup }) {
  const [selected, setSelected] = useState(setup.currentStep);
  const heading = useRef<HTMLHeadingElement>(null);
  const previous = useRef(selected);
  useEffect(() => {
    if (previous.current !== selected) heading.current?.focus();
    previous.current = selected;
  }, [selected]);
  const step = setup.steps[selected];
  return <>
    <nav aria-label="Onboarding progress">
      <ol className="grid gap-2 sm:grid-cols-2 xl:grid-cols-4">
        {setup.steps.map((item, index) => <li key={item.id}>
          <button type="button" aria-label={`Step ${index + 1}: ${item.title}`} aria-current={selected === index ? 'step' : undefined}
            onClick={() => setSelected(index)}
            className={`flex h-full w-full items-start gap-3 rounded-md border p-3 text-left text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${selected === index ? 'border-primary bg-primary/5' : 'bg-card hover:bg-muted'}`}>
            <span aria-hidden="true" className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full border text-xs font-semibold">{item.complete ? <Check className="h-4 w-4" /> : index + 1}</span>
            <span><span className="block font-medium">{item.title}</span><span className="mt-1 block text-xs text-muted-foreground">{item.complete ? 'Complete' : selected === index ? 'Current step' : 'To do'}</span></span>
          </button>
        </li>)}
      </ol>
    </nav>
    <section aria-labelledby="setup-step-title" className="rounded-lg border bg-card p-5 sm:p-6 space-y-5">
      <div className="space-y-2"><p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">Step {selected + 1} of 4</p><h2 id="setup-step-title" ref={heading} tabIndex={-1} className="text-lg font-semibold outline-none">{step.title}</h2></div>
      {selected === 0 && <>
        <div className="space-y-3"><Building2 aria-hidden="true" className="h-6 w-6 text-primary" /><p>You are signed in to this workspace. Your account is ready to start property research.</p><p className="font-medium break-words">{setup.workspace?.name || 'Your workspace'}</p><p className="text-sm text-muted-foreground">You have {setup.role} access. Check that this is the team workspace you intend to use. Public demo records are never copied into it.</p></div>
        <button type="button" className={primary} onClick={() => setSelected(1)}>Continue to buying criteria <ArrowRight aria-hidden="true" className="h-4 w-4" /></button>
        <p className="text-sm"><Link to="/settings" className="underline underline-offset-4">Choose a different workspace</Link></p>
      </>}
      {selected === 1 && <>
        <p>Tell BuildSignals which properties belong on your research list.</p>
        {setup.buyBox ? <div className="space-y-2"><p className="font-medium break-words">{setup.buyBox.name}</p><p className="text-sm text-muted-foreground">{setup.buyBox.state || 'Any state'} · {setup.buyBox.county || 'Any county'} · {setup.buyBox.min_units ?? 'Any'}–{setup.buyBox.max_units ?? 'any'} units. Saved version {setup.buyBox.version}.</p><p className="text-sm">Your criteria are saved in this workspace. Fit describes the recorded facts; it is not an investment recommendation.</p></div> : <p className="text-sm text-muted-foreground">Choose a state, county or unit range. You can edit your criteria later; nothing is applied until you save.</p>}
        {setup.buyBox ? <><button type="button" className={primary} onClick={() => setSelected(2)}>Continue to property import <ArrowRight aria-hidden="true" className="h-4 w-4" /></button><p className="text-sm"><Link to="/property-buy-box" className="underline underline-offset-4">Edit buying criteria</Link></p></> : <Link to="/property-buy-box" className={primary}>Set buying criteria <ArrowRight aria-hidden="true" className="h-4 w-4" /></Link>}
      </>}
      {selected === 2 && <>
        <p>Bring your own property list. You do not need to create underwriting deals.</p><p className="text-sm text-muted-foreground">Download the CSV template, preview row errors and duplicates, then import the valid new rows. Importing does not verify the facts or fetch public records.</p>
        {setup.hasProperties ? <><p className="text-sm font-medium">Properties are saved in this workspace.</p><button type="button" className={primary} onClick={() => setSelected(3)}>Continue to property review <ArrowRight aria-hidden="true" className="h-4 w-4" /></button><p className="text-sm"><Link to="/property-intake" className="underline underline-offset-4">Import more properties</Link></p></> : <Link to="/property-intake" className={primary}>Import property CSV <ArrowRight aria-hidden="true" className="h-4 w-4" /></Link>}
      </>}
      {selected === 3 && <>
        <p>Review fit, sources and missing facts, then save, dismiss or mark a property for follow-up.</p><p className="text-sm text-muted-foreground">Open a property brief to check evidence and export the current snapshot. Review decisions never change underwriting or independently verify a source.</p>
        {setup.hasReviewedProperty && <p role="status" className="text-sm font-medium">Your first property review is saved. You can keep reviewing your list.</p>}
        {setup.hasProperties ? <Link to="/review-properties" className={primary}>Review properties <ArrowRight aria-hidden="true" className="h-4 w-4" /></Link> : <><p className="text-sm">Import a property before starting your review.</p><button type="button" className={primary} onClick={() => setSelected(2)}>Go to property import</button></>}
      </>}
      {selected > 0 && <div className="border-t pt-4"><button type="button" className={secondary} onClick={() => setSelected(value => value - 1)}><ArrowLeft aria-hidden="true" className="mr-2 h-4 w-4" />Back</button></div>}
    </section>
  </>;
}

export function PilotOnboardingView({ setup }: { setup: Setup }) {
  const [refreshRevision, setRefreshRevision] = useState(0);
  const scopeRef = useRef(setup.scope);
  scopeRef.current = setup.scope;
  async function refreshSavedProgress() {
    const expectedScope = setup.scope;
    await setup.refetch();
    if (scopeRef.current === expectedScope) setRefreshRevision(value => value + 1);
  }
  return <Layout><div className="mx-auto w-full max-w-5xl space-y-6 p-4 pb-24 md:p-6 md:pb-6">
    <header className="space-y-2"><p className="text-sm font-medium text-primary">Your property research workspace</p><h1 className="text-2xl font-semibold tracking-tight">Set up your workspace</h1><p className="max-w-2xl text-sm text-muted-foreground">Turn a property list into a shortlist with sourced facts and clear gaps to investigate. Four steps get you to your first review.</p></header>
    {!setup.enabled ? <section className="rounded-lg border bg-card p-5 space-y-3"><h2 className="font-semibold">Use a private workspace</h2><p className="text-sm">The public demo is read-only. Sign in or create an account to save criteria and review your own property list.</p><Link to="/register" className={primary}>Create a private workspace</Link></section> : (setup.isLoading || setup.isFetching) ? <p role="status" aria-live="polite">Loading your saved setup…</p> : setup.isError ? <section className="rounded-lg border p-5 space-y-3"><p role="alert">Could not confirm setup for this workspace. No completion is assumed.</p><button type="button" className={secondary} disabled={setup.isFetching} onClick={() => void setup.refetch()}>Retry setup</button></section> : !setup.canWrite ? <section className="rounded-lg border bg-card p-5 space-y-3"><h2 className="font-semibold">You have read-only access</h2><p className="text-sm">An editor or administrator can save buying criteria, import properties and record reviews. You can read the properties already shared with this workspace.</p><Link to="/review-properties" className={primary}>Review properties</Link></section> : <>
      <SetupSteps key={`${setup.scope}:${refreshRevision}:${setup.steps.map(item => Number(item.complete)).join('')}`} setup={setup} />
      <div className="flex flex-wrap items-center justify-between gap-3 text-sm"><p className="text-muted-foreground">Progress reflects saved data in this workspace.</p><button className={secondary} disabled={setup.isFetching} onClick={() => void refreshSavedProgress()}>{setup.isFetching ? 'Refreshing setup…' : 'Refresh saved progress'}</button></div>
    </>}
  </div></Layout>;
}

export function PilotOnboarding() {
  const setup = usePilotSetup();
  return <PilotOnboardingView setup={setup} />;
}

export default PilotOnboarding;
