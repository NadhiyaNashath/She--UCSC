import type { Route, RouteComparisonResult } from '../../../services/contracts';

const quickest = (routes: Route[]) =>
  routes.reduce((best, route) => (route.durationSeconds < best.durationSeconds ? route : best), routes[0]);

// The route selected when a comparison arrives. Reported exposure comes first:
// only routes passing the fewest reported areas are considered. When those pass
// none, there is nothing to weigh and the quickest of them is chosen; otherwise
// the least exposed. A route avoiding the areas that was not recommended takes
// longer than the extra time chosen: it is offered, not chosen for them.
export function defaultRouteId(
  result: Pick<RouteComparisonResult, 'routes' | 'lowestExposureRouteId' | 'recommendedRouteId' | 'clearRouteId'>,
): string {
  const longer = result.recommendedRouteId === null ? result.clearRouteId : null;
  const routes = result.routes.filter((route) => route.id !== longer);
  const fewest = Math.min(...routes.map((route) => route.hotspotsPassed));
  const candidates = routes.filter((route) => route.hotspotsPassed === fewest);
  const leastExposed = candidates.find((route) => route.id === result.lowestExposureRouteId);
  return (fewest > 0 && leastExposed ? leastExposed : quickest(candidates)).id;
}
