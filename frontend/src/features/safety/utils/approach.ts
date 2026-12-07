import type { Coordinate, Hotspot, TravelMode } from '../../../services/contracts';

// Telling a traveller about a reported area before she is in it, not after.
// Everything here runs on the phone from the areas the map already holds:
// no position leaves the device to work out a warning.

const EARTH_RADIUS_M = 6_371_000;

// How far ahead to look: a few minutes of travel, so there is still a choice.
export const LOOKAHEAD_M: Record<TravelMode, number> = { walk: 300, drive: 1_000 };
// This close, an area is mentioned whichever way she is going: turns are hard
// to predict at street scale.
export const CLOSE_RING_M = 100;
// With no route, "ahead" is the direction of travel, give or take this much.
export const HEADING_CONE_DEG = 45;
// Further than this from the planned line, she has left it: direction takes over.
export const OFF_ROUTE_M = 60;
// An area is forgotten (and may be warned about again) only once she is this
// far beyond the look-ahead, so GPS jitter at the edge does not repeat a warning.
export const CLEAR_MARGIN_M = 100;
// A rougher fix than this could invent an approach, so it is not used.
export const MAX_WARNING_ACCURACY_M = 100;
// Direction is read only from real movement, not from a phone standing still.
const MIN_HEADING_TRAVEL_M = 20;
// Spacing of the points checked along the route ahead.
const STEP_M = 20;

export interface Approach {
  area: Hotspot;
  // Distance to the area's edge: along the route when following one,
  // otherwise in a straight line.
  metersAhead: number;
}

// approaching: warned about. inside: in it now. passed: was in it, has left.
export type WarningPhase = 'approaching' | 'inside' | 'passed';

const toRad = (deg: number) => (deg * Math.PI) / 180;

export function haversineM(a: Coordinate, b: Coordinate): number {
  const dLat = toRad(b.latitude - a.latitude);
  const dLon = toRad(b.longitude - a.longitude);
  const h = Math.sin(dLat / 2) ** 2
    + Math.cos(toRad(a.latitude)) * Math.cos(toRad(b.latitude)) * Math.sin(dLon / 2) ** 2;
  return 2 * EARTH_RADIUS_M * Math.asin(Math.sqrt(h));
}

// Negative inside the area.
export function distanceToEdgeM(position: Coordinate, area: Hotspot): number {
  return haversineM(position, area.center) - area.radiusM;
}

export function areasContaining(position: Coordinate, areas: readonly Hotspot[]): Hotspot[] {
  return areas.filter((area) => distanceToEdgeM(position, area) <= 0);
}

// Compass bearing from one place to another, 0 to 360 with 0 north.
export function bearingDeg(from: Coordinate, to: Coordinate): number {
  const x = (to.longitude - from.longitude) * Math.cos(toRad(from.latitude));
  const y = to.latitude - from.latitude;
  return ((Math.atan2(x, y) * 180) / Math.PI + 360) % 360;
}

function angleApart(a: number, b: number): number {
  const apart = Math.abs(a - b) % 360;
  return apart > 180 ? 360 - apart : apart;
}

// Direction of travel from recent fixes, oldest first: from the latest back to
// the last fix far enough away to be movement. Null when standing still.
export function headingFrom(fixes: readonly Coordinate[]): number | null {
  const last = fixes.at(-1);
  if (!last) return null;
  for (let index = fixes.length - 2; index >= 0; index -= 1) {
    if (haversineM(fixes[index], last) >= MIN_HEADING_TRAVEL_M) return bearingDeg(fixes[index], last);
  }
  return null;
}

export interface RouteSpot {
  // The stretch (points[stretch] to points[stretch + 1]) holding the closest place.
  stretch: number;
  // How far along that stretch, from 0 to 1.
  share: number;
  point: Coordinate;
  awayM: number;
}

// The closest place on the route to a position. Flat coordinates around the
// position: accurate enough over a street.
export function closestOnRoute(points: readonly Coordinate[], position: Coordinate): RouteSpot | null {
  if (points.length < 2) return null;
  const scale = Math.cos(toRad(position.latitude));
  const flat = (point: Coordinate) => ({
    x: (point.longitude - position.longitude) * scale, y: point.latitude - position.latitude,
  });
  let best = Infinity;
  let stretch = 0;
  let share = 0;
  for (let i = 0; i < points.length - 1; i += 1) {
    const a = flat(points[i]);
    const b = flat(points[i + 1]);
    const dx = b.x - a.x;
    const dy = b.y - a.y;
    const length = dx * dx + dy * dy;
    const along = length === 0 ? 0 : Math.min(1, Math.max(0, -(a.x * dx + a.y * dy) / length));
    const away = Math.hypot(a.x + along * dx, a.y + along * dy);
    if (away < best) { best = away; stretch = i; share = along; }
  }
  const point = between(points[stretch], points[stretch + 1], share);
  return { stretch, share, point, awayM: haversineM(position, point) };
}

function between(a: Coordinate, b: Coordinate, share: number): Coordinate {
  return {
    latitude: a.latitude + (b.latitude - a.latitude) * share,
    longitude: a.longitude + (b.longitude - a.longitude) * share,
  };
}

// Areas the route enters within the look-ahead, nearest first, with the
// distance along the route to each one's edge. An area beside the road that the
// route does not enter is not mentioned; nor is one she is already in.
export function aheadOnRoute(points: readonly Coordinate[], position: Coordinate, areas: readonly Hotspot[],
  lookaheadM: number): Approach[] {
  const spot = closestOnRoute(points, position);
  if (!spot) return [];
  // Anything further than this cannot be reached within the look-ahead.
  let left = areas.filter((area) => distanceToEdgeM(position, area) > 0
    && distanceToEdgeM(position, area) <= spot.awayM + lookaheadM);
  const found: Approach[] = [];
  const check = (place: Coordinate, metersAhead: number) => {
    left = left.filter((area) => {
      if (distanceToEdgeM(place, area) > 0) return true;
      found.push({ area, metersAhead });
      return false;
    });
  };
  let travelled = 0;
  let from = spot.point;
  for (let i = spot.stretch; i < points.length - 1 && left.length > 0; i += 1) {
    const to = points[i + 1];
    const length = haversineM(from, to);
    for (let along = 0; along < length; along += STEP_M) {
      if (travelled + along > lookaheadM) return found;
      check(between(from, to, along / length), Math.round(travelled + along));
    }
    travelled += length;
    from = to;
  }
  if (travelled <= lookaheadM) check(from, Math.round(travelled));
  return found;
}

// Where travel would meet the area's edge, going straight on; null if it would not.
function straightOnMeetsM(position: Coordinate, heading: number, area: Hotspot): number | null {
  const metresPerDegree = (Math.PI * EARTH_RADIUS_M) / 180;
  const x = (area.center.longitude - position.longitude) * Math.cos(toRad(position.latitude)) * metresPerDegree;
  const y = (area.center.latitude - position.latitude) * metresPerDegree;
  const along = x * Math.sin(toRad(heading)) + y * Math.cos(toRad(heading));
  const across = x * x + y * y - along * along;
  if (along <= 0 || across > area.radiusM ** 2) return null;
  return along - Math.sqrt(area.radiusM ** 2 - across);
}

// With no route to go by: areas in the direction of travel within the
// look-ahead, and any area very close whatever the direction.
export function aheadByHeading(position: Coordinate, heading: number | null, areas: readonly Hotspot[],
  lookaheadM: number): Approach[] {
  const found: Approach[] = [];
  for (const area of areas) {
    const edge = distanceToEdgeM(position, area);
    if (edge <= 0 || edge > lookaheadM) continue;
    const ahead = heading !== null && (
      angleApart(bearingDeg(position, area.center), heading) <= HEADING_CONE_DEG
      || (straightOnMeetsM(position, heading, area) ?? Infinity) <= lookaheadM);
    if (edge <= CLOSE_RING_M || ahead) found.push({ area, metersAhead: Math.round(edge) });
  }
  return found.sort((a, b) => a.metersAhead - b.metersAhead);
}

export interface WarningStep {
  phases: Map<string, WarningPhase>;
  // Areas to buzz about on this fix.
  newlyAhead: string[];
  newlyInside: string[];
}

// One fix's worth of warnings: each area is announced once as it comes up and
// once on entering, and not again until she has left it well behind.
export function stepWarnings(previous: ReadonlyMap<string, WarningPhase>, ahead: readonly Approach[],
  inside: readonly Hotspot[], position: Coordinate, areas: readonly Hotspot[], lookaheadM: number): WarningStep {
  const phases = new Map(previous);
  const newlyAhead: string[] = [];
  const newlyInside: string[] = [];
  const insideIds = new Set(inside.map((area) => area.id));

  for (const id of insideIds) {
    const was = phases.get(id);
    // Back in after stepping out at the edge is not news.
    if (was !== 'inside' && was !== 'passed') newlyInside.push(id);
    phases.set(id, 'inside');
  }
  for (const [id, phase] of phases) {
    if (phase === 'inside' && !insideIds.has(id)) phases.set(id, 'passed');
  }
  for (const { area } of ahead) {
    if (!phases.has(area.id)) { phases.set(area.id, 'approaching'); newlyAhead.push(area.id); }
  }
  const byId = new Map(areas.map((area) => [area.id, area]));
  for (const id of [...phases.keys()]) {
    const area = byId.get(id);
    if (!area || (!insideIds.has(id) && distanceToEdgeM(position, area) > lookaheadM + CLEAR_MARGIN_M)) {
      phases.delete(id);
    }
  }
  return { phases, newlyAhead, newlyInside };
}
