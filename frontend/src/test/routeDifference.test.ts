import { routeDifference } from '../features/safety/utils/routeDifference';
import type { Route } from '../services/contracts';

const route = (durationSeconds: number, areaDistanceMeters: number, hotspotsPassed: number) =>
  ({ durationSeconds, areaDistanceMeters, hotspotsPassed }) as Route;

describe('comparing a chosen route with the suggested one', () => {
  const suggested = route(1500, 2000, 1);

  it('says what is gained and what it costs', () => {
    expect(routeDifference(route(1320, 4000, 1), suggested)).toEqual([
      { key: 'quicker', values: { minutes: 3 } }, { key: 'moreNear', values: { km: '2.0' } }, { key: 'sameAreas' },
    ]);
    expect(routeDifference(route(1800, 0, 0), suggested)).toEqual([
      { key: 'longer', values: { minutes: 5 } }, { key: 'lessNear', values: { km: '2.0' } },
      { key: 'fewerAreas', values: { count: 1 } },
    ]);
  });

  it('leaves out differences too small to matter', () => {
    expect(routeDifference(route(1530, 2050, 2), suggested)).toEqual([
      { key: 'sameTime' }, { key: 'moreAreas', values: { count: 1 } },
    ]);
  });
});
