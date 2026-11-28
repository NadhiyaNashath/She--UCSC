import type { Route, RouteComparisonResult } from '../../../services/contracts';

const quickest = (routes: Route[]) =>
  routes.reduce((best, route) => (route.durationSeconds < best.durationSeconds ? route : best), routes[0]);

// The route selected when a comparison arrives. Reported exposure comes first:
// only routes passing the fewest reported areas are considered, however long
// they take. When those pass none, there is nothing to weigh and the quickest of
// them is chosen; otherwise the least exposed.
export function defaultRouteId(result: Pick<RouteComparisonResult, 'routes' | 'lowestExposureRouteId'>): string {
  const fewest = Math.min(...result.routes.map((route) => route.hotspotsPassed));
  const candidates = result.routes.filter((route) => route.hotspotsPassed === fewest);
  const leastExposed = candidates.find((route) => route.id === result.lowestExposureRouteId);
  return (fewest > 0 && leastExposed ? leastExposed : quickest(candidates)).id;
}
