import type { Coordinate, Hotspot } from '../../../services/contracts';

// The narrowest view the map opens on, in degrees (about 5.5 km): a single area
// is shown in its neighbourhood instead of filling the screen.
export const MIN_VIEW_SPAN = 0.05;
const METRES_PER_DEGREE = 111_320;
// The closest a tap on an area zooms in to, in degrees (about 2.5 km across).
export const CLOSE_UP_MIN_SPAN = 0.022;

// The view to move to when an area is tapped, or null when the map already shows
// it at least that closely. `viewSpan` is the width on screen, in degrees.
export function closeUpOn(area: Pick<Hotspot, 'center' | 'radiusM'>, viewSpan: number | null) {
  const span = Math.max(CLOSE_UP_MIN_SPAN, (area.radiusM * 2 / METRES_PER_DEGREE) * 1.6);
  if (viewSpan !== null && viewSpan <= span * 1.25) return null;
  return {
    // Above the middle: the area's card covers the foot of the map.
    latitude: area.center.latitude - span * 0.2, longitude: area.center.longitude,
    latitudeDelta: span, longitudeDelta: span,
  };
}

// Two opposite corners of a view holding every area's whole circle.
export function frameAreas(areas: Pick<Hotspot, 'center' | 'radiusM'>[]): [Coordinate, Coordinate] | null {
  if (areas.length === 0) return null;
  const bounds = (axis: 'latitude' | 'longitude') => {
    const low = Math.min(...areas.map((area) => area.center[axis] - area.radiusM / METRES_PER_DEGREE));
    const high = Math.max(...areas.map((area) => area.center[axis] + area.radiusM / METRES_PER_DEGREE));
    const spare = Math.max(0, MIN_VIEW_SPAN - (high - low)) / 2;
    return [low - spare, high + spare] as const;
  };
  const [south, north] = bounds('latitude');
  const [west, east] = bounds('longitude');
  return [{ latitude: south, longitude: west }, { latitude: north, longitude: east }];
}
