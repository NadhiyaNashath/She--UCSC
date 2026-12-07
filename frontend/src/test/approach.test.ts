import {
  aheadByHeading,
  aheadOnRoute,
  headingFrom,
  stepWarnings,
  type WarningPhase,
} from '../features/safety/utils/approach';
import type { Hotspot } from '../services/contracts';
import { demoHotspots } from '../services/mocks/fixtures/safetyMap';

const area = (id: string, latitude: number, longitude: number, radiusM = 500): Hotspot => ({
  ...demoHotspots.hotspots[0], id, center: { latitude, longitude }, radiusM,
});
const at = (latitude: number, longitude = 79.85) => ({ latitude, longitude });

// A straight road north along 79.85, about 5.5 km long.
const road = [at(6.9), at(6.95)];
// On the road; its edge crosses the road at about 6.9105.
const onRoad = area('on-road', 6.915, 79.85);
// About 770 m east of the road: the road passes it by.
const beside = area('beside', 6.909, 79.857);

describe('areas ahead on the route', () => {
  it('finds an area the route enters, with the distance along the road to its edge', () => {
    const [found, ...rest] = aheadOnRoute(road, at(6.909), [onRoad, beside], 300);
    expect(rest).toEqual([]);
    expect(found.area.id).toBe('on-road');
    // About 167 m, give or take the 20 m between points checked.
    expect(found.metersAhead).toBeGreaterThan(140);
    expect(found.metersAhead).toBeLessThan(190);
  });

  it('looks no further than the look-ahead', () => {
    expect(aheadOnRoute(road, at(6.905), [onRoad], 300)).toEqual([]);
    expect(aheadOnRoute(road, at(6.905), [onRoad], 1000)).toHaveLength(1);
  });

  it('ignores an area already passed, and one she is in', () => {
    expect(aheadOnRoute(road, at(6.922), [onRoad], 300)).toEqual([]);
    expect(aheadOnRoute(road, at(6.915), [onRoad], 300)).toEqual([]);
  });
});

describe('areas ahead by direction of travel', () => {
  const here = at(6.9);
  const north = 0;
  // Each about 280 m from its edge.
  const inFront = area('in-front', 6.907, 79.85);
  const behind = area('behind', 6.893, 79.85);
  // About 80 m from its edge, behind her.
  const closeBehind = area('close-behind', 6.8948, 79.85);

  it('warns about an area in the direction she is moving, not one behind', () => {
    expect(aheadByHeading(here, north, [inFront, behind], 300).map((a) => a.area.id)).toEqual(['in-front']);
  });

  it('warns about a very close area whichever way she is going', () => {
    expect(aheadByHeading(here, north, [closeBehind, behind], 300).map((a) => a.area.id)).toEqual(['close-behind']);
  });

  it('warns only about very close areas while her direction is unknown', () => {
    expect(aheadByHeading(here, null, [inFront, closeBehind], 300).map((a) => a.area.id)).toEqual(['close-behind']);
  });

  it('counts an area whose edge lies straight ahead, though its centre is off to the side', () => {
    // Centre about 50° east of north, 150 m from its edge, but a 1 km circle
    // reaches across her path about 270 m on.
    const wide = area('wide', 6.9066, 79.858, 1000);
    expect(aheadByHeading(here, north, [wide], 300).map((a) => a.area.id)).toEqual(['wide']);
  });
});

describe('direction of travel', () => {
  it('reads the direction from real movement', () => {
    expect(headingFrom([at(6.9), at(6.9002), at(6.9005)])).toBeCloseTo(0, 0);
    expect(headingFrom([at(6.9005), at(6.9)])).toBeCloseTo(180, 0);
  });

  it('has none while standing still, however the position jitters', () => {
    expect(headingFrom([at(6.9), at(6.90005), at(6.89996, 79.85004), at(6.90003)])).toBeNull();
    expect(headingFrom([])).toBeNull();
  });
});

describe('warning once per area', () => {
  const target = area('a', 6.915, 79.85);
  const step = (phases: ReadonlyMap<string, WarningPhase>, position: ReturnType<typeof at>) => stepWarnings(
    phases, aheadOnRoute(road, position, [target], 300),
    position.latitude > 6.9105 && position.latitude < 6.9195 ? [target] : [], position, [target], 300);

  it('announces coming up and entering once each, and again only once left well behind', () => {
    let state = step(new Map(), at(6.909));
    expect(state.newlyAhead).toEqual(['a']);
    state = step(state.phases, at(6.9095));
    expect(state.newlyAhead).toEqual([]);
    state = step(state.phases, at(6.911));
    expect(state.newlyInside).toEqual(['a']);
    // Stepping out at the edge and back in is not news.
    state = step(state.phases, at(6.9196));
    state = step(state.phases, at(6.919));
    expect(state.newlyInside).toEqual([]);
    // Well past it, the area is forgotten.
    state = step(state.phases, at(6.926));
    expect(state.phases.has('a')).toBe(false);
  });
});
