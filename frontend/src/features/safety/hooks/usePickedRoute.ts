import type { RouteComparisonResult } from '../../../services/contracts';
import { useRouteAdvice } from './useRouteAdvice';

// What the route list and the advice both need to know about a comparison. The
// agent's pick arrives with its advice and replaces the rules' suggestion, so
// the label, the advice and the selected card never disagree.
export function usePickedRoute(comparison: RouteComparisonResult) {
  const adviceState = useRouteAdvice(comparison.advice.caseId, comparison.advice.status);
  const ready = adviceState.query.data?.status === 'ready' ? adviceState.query.data : null;
  const picked = comparison.routes.find((route) => route.id === ready?.recommendedRouteId)?.id ?? null;
  const quickest = comparison.routes.reduce(
    (best, route) => (route.durationSeconds < best.durationSeconds ? route : best), comparison.routes[0]);
  return {
    adviceState,
    picked,
    recommendedId: picked ?? comparison.recommendedRouteId,
    quickest,
    // Nothing reported on the quickest way: there is nothing to go round.
    nothingToAvoid: quickest.hotspotsPassed === 0 || comparison.reasonCodes.includes('fastest_already_clear'),
  };
}
