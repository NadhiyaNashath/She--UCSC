import { defaultRouteId } from '../features/safety/utils/defaultRoute';
import type { Route } from '../services/contracts';

const route = (id: string, minutes: number, hotspotsPassed: number) =>
  ({ id, durationSeconds: minutes * 60, hotspotsPassed }) as Route;

const choose = (routes: Route[], lowestExposureRouteId: string | null = null,
  clearRouteId: string | null = null, recommendedRouteId: string | null = null) =>
  defaultRouteId({ routes, lowestExposureRouteId, clearRouteId, recommendedRouteId });

describe('the route selected first', () => {
  it('is the quickest when nothing is reported on any route', () => {
    // Even when the scorer ranks a slower one a shade further from areas.
    expect(choose([route('a', 35, 0), route('b', 32, 0), route('c', 42, 0)], 'c')).toBe('b');
  });

  it('avoids reported areas even when that takes much longer', () => {
    expect(choose([route('a', 10, 2), route('b', 12, 1), route('c', 40, 0)], 'c')).toBe('c');
  });

  it('passes the fewest areas when none avoids them all', () => {
    expect(choose([route('a', 10, 3), route('b', 25, 1), route('c', 12, 2)], 'b')).toBe('b');
  });

  it('takes the least exposed of routes passing the same number of areas', () => {
    expect(choose([route('a', 10, 1), route('b', 12, 1)], 'b')).toBe('b');
  });

  it('leaves a clear route that takes longer than the extra time for the traveller to choose', () => {
    const routes = [route('a', 27, 1), route('b', 35, 1), route('c', 38, 0)];
    expect(choose(routes, 'c', 'c')).toBe('a');
    // Recommended, it is chosen.
    expect(choose(routes, 'c', 'c', 'c')).toBe('c');
  });

  it('is the quickest of those passing none when others pass some', () => {
    expect(choose([route('a', 10, 2), route('b', 30, 0), route('c', 20, 0)], 'b')).toBe('c');
  });
});
