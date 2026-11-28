import { hasArrived } from '../features/safety/hooks/useLiveJourney';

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
