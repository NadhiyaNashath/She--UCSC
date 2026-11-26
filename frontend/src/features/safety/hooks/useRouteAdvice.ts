import { useQuery, useQueryClient } from '@tanstack/react-query';

import { services } from '../../../services';
import { queryKeys } from '../../../services/queryKeys';

export const MAX_POLLS = 30;

// Route Risk runs as a background job after the comparison returns, so the app
// polls briefly. It stops as soon as the advice is ready or unavailable.
export function useRouteAdvice(caseId: string | null, initialStatus: 'pending' | 'unavailable' | null) {
  const queryKey = queryKeys.routeAdvice(caseId ?? '');
  const queryClient = useQueryClient();
  const query = useQuery({
    queryKey,
    queryFn: () => services.safetyMap.getRouteAdvice(caseId ?? ''),
    enabled: Boolean(caseId) && initialStatus === 'pending',
    // A job that has not finished in about a minute is not coming: stop asking,
    // and the card says advice is unavailable.
    refetchInterval: (query) =>
      query.state.data?.status === 'pending' && query.state.dataUpdateCount < MAX_POLLS ? 2_000 : false,
    retry: 2,
    staleTime: Infinity,
  });
  const polls = queryClient.getQueryState(queryKey)?.dataUpdateCount ?? 0;
  return { query, timedOut: query.data?.status === 'pending' && polls >= MAX_POLLS };
}
