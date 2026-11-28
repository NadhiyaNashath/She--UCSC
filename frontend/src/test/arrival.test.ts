import { hasArrived, haversineM, remainingAlong } from '../features/safety/hooks/useLiveJourney';

const destination = { latitude: 6.9, longitude: 79.86 };
// About 20 m and 50 m north of the destination.
const near = { latitude: 6.90018, longitude: 79.86 };
const street = { latitude: 6.90045, longitude: 79.86 };

describe('arrival', () => {
  it('counts a precise fix at the destination', () => {
    expect(hasArrived(near, 10, destination)).toBe(true);
    expect(hasArrived(near, null, destination)).toBe(true);
  });

  it('does not count being still down the road', () => {
    expect(hasArrived(street, 5, destination)).toBe(false);
  });

  it('does not count a rough fix, however close it claims to be', () => {
    expect(hasArrived(near, 80, destination)).toBe(false);
  });
});

describe('distance left along the route', () => {
  // A single straight stretch of about 1.1 km, with no points in between.
  const route = { geometry: [{ latitude: 6.9, longitude: 79.85 }, { latitude: 6.91, longitude: 79.85 }] };
  const full = haversineM(route.geometry[0], route.geometry[1]);
  const at = (latitude: number, longitude = 79.85) => remainingAlong(route, { latitude, longitude });

  it('counts down steadily along a long straight stretch', () => {
    expect(at(6.9025)).toBeCloseTo(full * 0.75, 0);
    expect(at(6.905)).toBeCloseTo(full * 0.5, 0);
    expect(at(6.9075)).toBeCloseTo(full * 0.25, 0);
  });

  it('measures from the closest place on the road when beside it', () => {
    expect(at(6.905, 79.8512)).toBeCloseTo(full * 0.5, 0);
  });

  it('never goes past either end', () => {
    expect(at(6.89)).toBeCloseTo(full, 0);
    expect(at(6.92)).toBeCloseTo(0, 0);
  });
});
