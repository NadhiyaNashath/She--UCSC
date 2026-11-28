import { frameAreas, MIN_VIEW_SPAN } from '../features/safety/utils/frameAreas';

const area = (latitude: number, longitude: number, radiusM = 500) => ({ center: { latitude, longitude }, radiusM });

describe('the map\'s opening view', () => {
  it('shows a single area in its neighbourhood, not filling the screen', () => {
    const [southWest, northEast] = frameAreas([area(6.893, 79.861)])!;
    expect(northEast.latitude - southWest.latitude).toBeCloseTo(MIN_VIEW_SPAN, 6);
    expect(northEast.longitude - southWest.longitude).toBeCloseTo(MIN_VIEW_SPAN, 6);
    expect((northEast.latitude + southWest.latitude) / 2).toBeCloseTo(6.893, 6);
  });

  it('holds every area, circles included, when they are far apart', () => {
    const [southWest, northEast] = frameAreas([area(6.9, 79.86, 1000), area(7.3, 80.6, 1000)])!;
    expect(southWest.latitude).toBeLessThan(6.9 - 0.008);
    expect(northEast.longitude).toBeGreaterThan(80.6 + 0.008);
  });

  it('has nothing to frame without areas', () => {
    expect(frameAreas([])).toBeNull();
  });
});
