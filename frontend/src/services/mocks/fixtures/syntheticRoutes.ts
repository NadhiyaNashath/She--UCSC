import type {
  Coordinate,
  Hotspot,
  Route,
  RouteComparisonResult,
  RouteRole,
  TravelMode,
} from '../../contracts';

// Builds synthetic routes between any two points so the planner can be explored
// offline (mock data mode). A stand-in for OSRM: the paths ignore the street
// network and are flagged usesStreetNetwork: false, so the app says they are
// approximate. Decision rules mirror project/app/modules/journeys/routing.py.

const EARTH_RADIUS_M = 6_371_000;

// ~1.35 m/s on foot, ~8.3 m/s (30 km/h) in city traffic.
const SPEED_MPS: Record<TravelMode, number> = { walk: 1.35, drive: 8.3 };

export function distanceMeters(a: Coordinate, b: Coordinate) {
  const toRad = (value: number) => (value * Math.PI) / 180;
  const dLat = toRad(b.latitude - a.latitude);
  const dLon = toRad(b.longitude - a.longitude);
  const lat1 = toRad(a.latitude);
  const lat2 = toRad(b.latitude);
  const h =
    Math.sin(dLat / 2) ** 2 + Math.cos(lat1) * Math.cos(lat2) * Math.sin(dLon / 2) ** 2;
  return 2 * EARTH_RADIUS_M * Math.asin(Math.sqrt(h));
}

// Quadratic bend away from the straight line, so alternatives are visibly
// different paths rather than the same line drawn twice.
function buildGeometry(origin: Coordinate, destination: Coordinate, bend: number): Coordinate[] {
  const steps = 12;
  const normalLat = -(destination.longitude - origin.longitude);
  const normalLon = destination.latitude - origin.latitude;
  return Array.from({ length: steps + 1 }, (_, index) => {
    const t = index / steps;
    const offset = bend * 4 * t * (1 - t);
    return {
      latitude: origin.latitude + (destination.latitude - origin.latitude) * t + normalLat * offset,
      longitude:
        origin.longitude + (destination.longitude - origin.longitude) * t + normalLon * offset,
    };
  });
}

function pathLengthMeters(geometry: Coordinate[]) {
  return geometry.reduce(
    (total, point, index) => (index === 0 ? 0 : total + distanceMeters(geometry[index - 1], point)),
    0,
  );
}

function hotspotsOnPath(geometry: Coordinate[], hotspots: Hotspot[]) {
  return hotspots.filter((hotspot) =>
    geometry.some((point) => distanceMeters(point, hotspot.center) <= hotspot.radiusM),
  );
}

// Confidence weights the contribution: an area the AI was unsure about pushes
// a route down less than one it understood clearly. Unknown counts in full.
function exposureOf(passed: Hotspot[]) {
  return Math.min(100, Math.round(
    passed.reduce((total, hotspot) => total + hotspot.intensity * (hotspot.meanConfidence ?? 1) * 45, 0),
  ));
}

type Draft = Omit<Route, 'extraDurationSeconds' | 'recommended' | 'reasoning'> & {
  avoidablePassed: number;
  avoidableScore: number;
};

function buildRoute(id: string, origin: Coordinate, destination: Coordinate, bend: number,
  hotspots: Hotspot[], avoidable: Hotspot[], travelMode: TravelMode): Draft {
  const geometry = buildGeometry(origin, destination, bend);
  const distance = pathLengthMeters(geometry);
  const passed = hotspotsOnPath(geometry, hotspots);
  const passedAvoidable = hotspotsOnPath(geometry, avoidable);
  return {
    id,
    role: 'alternative',
    durationSeconds: Math.round(distance / SPEED_MPS[travelMode]),
    distanceMeters: Math.round(distance),
    geometry,
    exposureScore: exposureOf(passed),
    hotspotsPassed: passed.length,
    // The demo draws lines, not streets: no distance inside areas is claimed.
    areaDistanceMeters: 0,
    incidentCategories: [...new Set(passed.flatMap((h) => h.topIncidentCategories))].slice(0, 3),
    safetyConcerns: [...new Set(passed.flatMap((h) => h.topSafetyConcerns))].slice(0, 3),
    // Police stations come from the backend's OpenStreetMap snapshot only.
    helpPoints: [],
    reportsByTime: null,
    avoidablePassed: passedAvoidable.length,
    avoidableScore: exposureOf(passedAvoidable),
  };
}

export function buildSyntheticComparison(
  origin: Coordinate,
  destination: Coordinate,
  hotspots: Hotspot[],
  evidenceLevel: RouteComparisonResult['evidenceLevel'],
  travelMode: TravelMode = 'walk',
): RouteComparisonResult {
  const contains = (point: Coordinate) =>
    hotspots.filter((hotspot) => distanceMeters(point, hotspot.center) <= hotspot.radiusM);
  const atOrigin = contains(origin);
  const atDestination = contains(destination);
  const unavoidable = new Set([...atOrigin, ...atDestination].map((hotspot) => hotspot.id));
  const avoidable = hotspots.filter((hotspot) => !unavoidable.has(hotspot.id));

  const drafts = [0, 0.22, -0.3].map((bend, index) =>
    buildRoute(`route-${index + 1}`, origin, destination, bend, hotspots, avoidable, travelMode));
  const fastest = drafts.reduce((a, b) => (b.durationSeconds < a.durationSeconds ? b : a), drafts[0]!);
  const withExtra = drafts.map((route) => ({
    ...route,
    role: (route.id === fastest.id ? 'fastest' : 'alternative') as RouteRole,
    extraDurationSeconds: Math.max(0, route.durationSeconds - fastest.durationSeconds),
  }));
  const rank = (a: Draft, b: Draft) =>
    a.avoidablePassed - b.avoidablePassed || a.avoidableScore - b.avoidableScore
    || a.durationSeconds - b.durationSeconds;
  const leastExposed = [...withExtra].sort(rank)[0];

  const fastestClear = fastest.avoidablePassed === 0;
  const nothingToAvoid = fastestClear || fastest.avoidableScore < 5;
  const clear = nothingToAvoid ? undefined : withExtra
    .filter((route) => route.avoidablePassed === 0)
    .sort((a, b) => a.durationSeconds - b.durationSeconds)[0];
  const best = nothingToAvoid ? undefined : withExtra
    .filter((route) => route.id !== fastest.id
      && route.avoidablePassed <= fastest.avoidablePassed
      && route.avoidableScore <= fastest.avoidableScore * 0.75
      && fastest.avoidableScore - route.avoidableScore >= 5
      && route.extraDurationSeconds <= Math.max(300, fastest.durationSeconds * 0.3))
    .sort(rank)[0];

  const reasonCodes: string[] = [];
  if (hotspots.length === 0) reasonCodes.push('no_reported_areas_nearby');
  else if (best) reasonCodes.push('recommended_lower_exposure');
  else if (fastestClear) reasonCodes.push('fastest_already_clear');
  else reasonCodes.push('no_better_route');
  if (clear && clear.id !== best?.id) reasonCodes.push('clear_route_available');
  if (atOrigin.length) reasonCodes.push('origin_in_reported_area');
  if (atDestination.length) reasonCodes.push('destination_in_reported_area');
  reasonCodes.push('approximate_geometry');

  const routes: Route[] = withExtra.map(({ avoidablePassed: _p, avoidableScore: _s, ...route }) => ({
    ...route,
    role: route.id === best?.id ? 'lower-exposure' : route.id === clear?.id ? 'avoids-all' : route.role,
    recommended: route.id === best?.id,
    reasoning: '',
  }));

  return {
    routes,
    recommendedRouteId: best?.id ?? null,
    lowestExposureRouteId: leastExposed?.id ?? null,
    clearRouteId: clear?.id ?? null,
    originInReportedArea: atOrigin.length > 0,
    destinationInReportedArea: atDestination.length > 0,
    evidenceLevel,
    travelMode,
    // Mock geometry is a drawn line, never the street network.
    usesStreetNetwork: false,
    pedestrianProfileAvailable: false,
    hotspotDataAvailable: true,
    reasonCodes,
    reasoning: '',
    advice: { caseId: 'mock-advice', status: 'unavailable' },
    // The demo draws lines, not streets: there is no extra time to choose.
    extraTime: 'default',
    extraTimeLimits: null,
    hiddenRoute: null,
    allRoutesExposed: false,
    timePeriod: 'all',
  };
}
