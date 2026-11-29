import { useMutation } from '@tanstack/react-query';
import { useCallback, useRef, useState } from 'react';

import { services } from '../../../services';
import type { RouteComparisonRequest, RouteComparisonResult } from '../../../services/contracts';

// A comparison already made can be shown again from memory for this long, so
// going back and forth does not ask the route agent (a limited AI service) twice.
const REUSE_MS = 10 * 60_000;

interface CompareOptions {
  // Accept a recent answer to the same request. Not used for the Compare
  // button, which always asks afresh.
  reuse?: boolean;
  onShown: (result: RouteComparisonResult) => void;
}

/**
 * The compared routes on screen. They stay up while another comparison loads,
 * until `reset` is called.
 */
export function useRouteComparison() {
  const [data, setData] = useState<RouteComparisonResult | undefined>(undefined);
  const seen = useRef(new Map<string, { at: number; result: RouteComparisonResult }>());
  const { mutate, reset: resetRequest, isPending, isError } = useMutation({
    mutationFn: (request: RouteComparisonRequest) => services.safetyMap.compareRoutes(request),
  });

  const compare = useCallback((request: RouteComparisonRequest, { reuse = false, onShown }: CompareOptions) => {
    const key = JSON.stringify(request);
    const found = reuse ? seen.current.get(key) : undefined;
    if (found && Date.now() - found.at < REUSE_MS) {
      resetRequest(); // an answer still on its way is no longer wanted
      setData(found.result);
      onShown(found.result);
      return;
    }
    mutate(request, {
      onSuccess: (result) => {
        seen.current.set(key, { at: Date.now(), result });
        setData(result);
        onShown(result);
      },
      // Routes for other choices must not stay up as if they answered this one.
      onError: () => setData(undefined),
    });
  }, [mutate, resetRequest]);

  const reset = useCallback(() => {
    resetRequest();
    setData(undefined);
  }, [resetRequest]);

  return { data, isPending, isError, compare, reset };
}
