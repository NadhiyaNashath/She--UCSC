import { useQuery } from '@tanstack/react-query';

import { services } from '../../../services';
import { queryKeys } from '../../../services/queryKeys';

// Map start view and travel modes come from the country record. Until it
// arrives (or if it cannot be read) the planner keeps the built-in defaults,
// so the map is never blocked on it.
export function useJourneyConfig() {
  return useQuery({
    queryKey: queryKeys.journeyConfig,
    queryFn: () => services.safetyMap.getJourneyConfig(),
    staleTime: Infinity,
    retry: 1,
  });
}
