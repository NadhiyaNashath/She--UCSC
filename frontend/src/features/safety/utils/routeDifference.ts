import type { Route } from '../../../services/contracts';

// Differences too small to be worth saying.
const MINUTE_S = 60;
const NEAR_M = 100;

export type RouteDifference =
  | { key: 'longer' | 'quicker'; values: { minutes: number } }
  | { key: 'sameTime' | 'sameAreas'; values?: undefined }
  | { key: 'moreNear' | 'lessNear'; values: { km: string } }
  | { key: 'moreAreas' | 'fewerAreas'; values: { count: number } };

// What choosing `picked` over `suggested` gains and costs, from route data alone.
export function routeDifference(picked: Route, suggested: Route): RouteDifference[] {
  const seconds = picked.durationSeconds - suggested.durationSeconds;
  const near = picked.areaDistanceMeters - suggested.areaDistanceMeters;
  const areas = picked.hotspotsPassed - suggested.hotspotsPassed;
  const found: RouteDifference[] = [Math.abs(seconds) < MINUTE_S
    ? { key: 'sameTime' }
    : { key: seconds > 0 ? 'longer' : 'quicker', values: { minutes: Math.round(Math.abs(seconds) / 60) } }];
  if (Math.abs(near) >= NEAR_M) {
    found.push({ key: near > 0 ? 'moreNear' : 'lessNear', values: { km: (Math.abs(near) / 1000).toFixed(1) } });
  }
  found.push(areas === 0 ? { key: 'sameAreas' }
    : { key: areas > 0 ? 'moreAreas' : 'fewerAreas', values: { count: Math.abs(areas) } });
  return found;
}
