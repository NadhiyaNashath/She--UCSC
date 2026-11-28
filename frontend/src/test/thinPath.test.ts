import { MAX_GEOMETRY_POINTS, thinPath } from '../services/api/journeys';

describe('shared route geometry', () => {
  it('thins a long route to the server limit without losing either end', () => {
    const path = Array.from({ length: 5001 }, (_, index) => index);
    const thinned = thinPath(path, MAX_GEOMETRY_POINTS);
    expect(thinned).toHaveLength(MAX_GEOMETRY_POINTS);
    expect(thinned[0]).toBe(0);
    expect(thinned[thinned.length - 1]).toBe(5000);
    expect(new Set(thinned).size).toBe(MAX_GEOMETRY_POINTS);
  });

  it('leaves a short route as it is', () => {
    expect(thinPath([1, 2, 3], MAX_GEOMETRY_POINTS)).toEqual([1, 2, 3]);
  });
});
