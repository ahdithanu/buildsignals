import { Link } from 'react-router-dom';
import { useAuth } from '@/contexts/AuthContext';
import { Layout } from '@/components/Layout';
import { usePilotSetup } from '@/hooks/usePilotSetup';
import { PilotOnboardingView } from './PilotOnboarding';
import { ReviewProperties } from './PropertyReview';
import Dashboard from './Dashboard';

function WritableHome() {
  const setup = usePilotSetup();
  if (!setup.enabled) return <Layout><section className="space-y-3 p-6"><h1 className="text-xl font-semibold">Choose your workspace</h1><p>Confirm a private workspace before starting your property review.</p><Link to="/settings" className="underline">Open workspace settings</Link></section></Layout>;
  if (setup.isLoading || setup.isFetching) return <Layout><p role="status" className="p-6" aria-live="polite">Loading your saved workspace…</p></Layout>;
  if (setup.isError) return <Layout><section className="space-y-3 p-6"><h1 className="text-xl font-semibold">Your workspace</h1><p role="alert">Could not confirm saved setup. Your properties have not been changed.</p><button className="min-h-11 rounded border px-4" onClick={() => void setup.refetch()}>Retry workspace setup</button><p><Link to="/review-properties" className="underline">Open property review</Link></p></section></Layout>;
  return setup.hasProperties ? <ReviewProperties key={setup.scope} /> : <PilotOnboardingView key={setup.scope} setup={setup} />;
}
export default function PilotHome() {
  const { role, isDemo } = useAuth();
  if (isDemo) return <Dashboard />;
  return role === 'admin' || role === 'editor' ? <WritableHome /> : <ReviewProperties />;
}
