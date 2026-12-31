import { useQuery } from '@tanstack/react-query';
import { authApi } from '@/api/auth';
import { apiClient } from '@/api/client';
import { propertyBuyBoxApi } from '@/api/propertyBuyBox';
import type { PropertyReviewList, PropertyReviewStatus } from '@/api/propertyReview';
import { useAuth } from '@/contexts/AuthContext';

export const pilotSetupSteps = [
  { id: 'workspace', title: 'Create workspace' },
  { id: 'criteria', title: 'Set buying criteria' },
  { id: 'import', title: 'Import properties' },
  { id: 'review', title: 'Review your first property' },
] as const;

async function reviewExists(status: PropertyReviewStatus | 'all') {
  // Only existence is needed. Do not download or scan a property corpus to infer setup.
  const page = await apiClient.get<PropertyReviewList>('/property-review', { status, limit: 1, offset: 0 });
  return page.items.length > 0;
}

export async function loadPilotSetup(organizationId: string) {
  const [organizations, criteria, hasProperties, saved, dismissed, followUp] = await Promise.all([
    authApi.myOrganizations(), propertyBuyBoxApi.get(), reviewExists('all'),
    reviewExists('saved'), reviewExists('dismissed'), reviewExists('follow_up'),
  ]);
  const workspace = organizations.find(item => item.organization.id === organizationId)?.organization;
  if (!workspace) throw new Error('Your current workspace could not be confirmed. Reload setup or sign in again.');
  return { workspace, buyBox: criteria.buy_box, hasProperties, hasReviewedProperty: saved || dismissed || followUp };
}

/** Setup reflects saved facts in this session's workspace, never a browser completion flag. */
export function usePilotSetup() {
  const { user, organizationId, role, isDemo, isLoading } = useAuth();
  const scope = JSON.stringify([user?.id, organizationId, role, isDemo]);
  const enabled = !!user && !!organizationId && !isDemo && !isLoading;
  const query = useQuery({
    queryKey: ['pilot-setup', scope],
    queryFn: () => loadPilotSetup(organizationId!),
    enabled,
    retry: false,
    staleTime: 0,
    refetchOnMount: 'always',
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
  });
  const complete = [!!query.data?.workspace, !!query.data?.buyBox, !!query.data?.hasProperties, !!query.data?.hasReviewedProperty];
  const firstIncomplete = complete.findIndex(value => !value);
  return {
    scope, enabled, canWrite: enabled && (role === 'admin' || role === 'editor'), role,
    workspace: query.data?.workspace ?? null, buyBox: query.data?.buyBox ?? null,
    hasProperties: query.data?.hasProperties ?? false,
    hasReviewedProperty: query.data?.hasReviewedProperty ?? false,
    steps: pilotSetupSteps.map((step, index) => ({ ...step, complete: complete[index] })),
    currentStep: firstIncomplete === -1 ? 3 : firstIncomplete,
    allComplete: complete.every(Boolean),
    isLoading: enabled && query.isLoading,
    isFetching: enabled && query.isFetching,
    isError: enabled && query.isError,
    error: query.error,
    refetch: query.refetch,
  };
}
