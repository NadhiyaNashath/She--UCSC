"""Owner A: OSRM candidate routes and route-exposure scoring (deterministic tools).

Ported from the previous safety-map module. Exposure is a relative indicator of
how much of a route runs near areas with reported incidents. It is never a
safety score: advice built on it says "lowest reported exposure", never "safe".

Coordinates are (lat, lng) tuples inside this file. OSRM's lng,lat order and
GeoJSON [lng, lat] arrays are converted once, at the edge.
"""

from dataclasses import dataclass, replace

import httpx
import numpy as np

from app.modules.journeys.config import get_journey_settings
from app.shared.schemas.hotspots import HotspotArea

Point = tuple[float, float]
Candidate = tuple[list[Point], float]  # geometry, OSRM duration in seconds (0 if unknown)

EARTH_RADIUS_M = 6_371_008.8
USER_AGENT = "SafeStep/0.1 (journey planner)"
WALKING_SPEED_MPS = 1.35
# Straight-line fallback for driving when OSRM is unreachable: ~30 km/h city traffic.
FALLBACK_DRIVING_SPEED_MPS = 8.3

# Route points are compared against areas every 25 m, so a long straight leg
# is not under-counted relative to a winding one.
SAMPLE_SPACING_M = 25.0
# An area's influence decays smoothly past its edge. Areas are at least 500 m
# across (1 km report grid), so the kernel scales with the area.
MIN_EXPOSURE_SIGMA_M = 120.0
# A route much longer than the fastest is not offered, even to pass fewer
# reported areas: up to 30% longer, with 5 to 15 extra minutes at the ends.
MIN_DETOUR_S = 5 * 60
MAX_DETOUR_S = 15 * 60
DETOUR_SHARE = 0.3


# Tests replace this with an httpx.MockTransport.
transport: httpx.AsyncBaseTransport | None = None


@dataclass(frozen=True, slots=True)
class ScoredRoute:
    id: str
    role: str  # fastest | lower-exposure | alternative | avoids-all
    duration_s: int
    distance_m: float
    geometry: list[Point]
    exposure_score: float
    hotspots_passed: int
    incident_categories: list[str]
    safety_concerns: list[str]
    extra_duration_s: int
    # Exposure from areas a route could actually avoid (not the ones around the
    # start or destination). Decisions use these; the totals above are displayed.
    avoidable_score: float = 0.0
    avoidable_passed: int = 0


@dataclass(frozen=True, slots=True)
class Comparison:
    routes: list[ScoredRoute]
    recommended_id: str | None
    lowest_exposure_id: str | None
    clear_id: str | None
    # The fastest route already enters no avoidable reported area.
    fastest_clear: bool = False
    # The only routes that may be recommended (the fewest reported areas).
    allowed_ids: tuple[str, ...] = ()
    # A route passing fewer areas was found, but it is too much longer to offer.
    long_detour_left_out: bool = False


def haversine_m(a: Point, b: Point) -> float:
    lat1, lon1, lat2, lon2 = np.radians([a[0], a[1], b[0], b[1]])
    h = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    return float(2 * EARTH_RADIUS_M * np.arcsin(np.sqrt(h)))


def path_length_m(geometry: list[Point]) -> float:
    return sum(haversine_m(geometry[i - 1], geometry[i]) for i in range(1, len(geometry)))


def _resample(geometry: list[Point]) -> list[Point]:
    if len(geometry) < 2:
        return list(geometry)
    samples = [geometry[0]]
    for start, end in zip(geometry, geometry[1:], strict=False):
        steps = max(1, int(haversine_m(start, end) // SAMPLE_SPACING_M))
        samples.extend(
            (start[0] + (end[0] - start[0]) * s / steps, start[1] + (end[1] - start[1]) * s / steps)
            for s in range(1, steps + 1)
        )
    return samples


def _centre(area: HotspotArea) -> Point:
    return (area.center.lat, area.center.lng)


def score_route(geometry: list[Point], areas: list[HotspotArea]) -> tuple[float, list[HotspotArea]]:
    """Length-normalised exposure (0-100) and the areas the route actually enters."""
    samples = _resample(geometry)
    if not samples or not areas:
        return 0.0, []
    passed: dict[str, HotspotArea] = {}
    total = 0.0
    for sample in samples:
        for area in areas:
            distance = haversine_m(sample, _centre(area))
            if distance <= area.radius_m:
                passed.setdefault(area.id, area)
            sigma = max(MIN_EXPOSURE_SIGMA_M, area.radius_m / 2)
            # Weight is AI confidence: an area the analysis understood poorly
            # moves a recommendation less than one it read clearly.
            total += area.intensity * area.weight * float(np.exp(-(distance ** 2) / (2 * sigma ** 2)))
    return round(min(100.0, total / len(samples) * 100), 1), list(passed.values())


def areas_containing(point: Point, areas: list[HotspotArea]) -> list[HotspotArea]:
    """An area around the journey's own start or end cannot be routed away from."""
    return [a for a in areas if haversine_m(point, _centre(a)) <= a.radius_m]


# --- OSRM ---------------------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class Router:
    """The OSRM instance that serves one routing region and travel mode."""

    base_url: str
    # True when it really routes this mode, so its durations can be trusted.
    own_profile: bool


def router_for(region: str, mode: str) -> Router:
    """Pick the instance from the country record's routing region."""
    settings = get_journey_settings()
    url = settings.osrm_regions.get(region, {}).get(mode)  # type: ignore[call-overload]
    if url:
        return Router(url, True)
    return Router(settings.osrm_base_url, mode == "drive" or settings.osrm_foot_profile_available)


def _profile(mode: str) -> str:
    return "foot" if mode == "walk" else "driving"


async def _osrm(client: httpx.AsyncClient, points: list[Point], mode: str, alternatives: bool,
                base_url: str) -> list[Candidate]:
    coordinates = ";".join(f"{lng:.6f},{lat:.6f}" for lat, lng in points)
    try:
        response = await client.get(
            f"{base_url.rstrip('/')}/route/v1/{_profile(mode)}/{coordinates}",
            params={"alternatives": "3" if alternatives else "false", "overview": "full",
                    "geometries": "geojson", "steps": "false"},
        )
        response.raise_for_status()
        payload = response.json()
    except (httpx.HTTPError, ValueError, TypeError):
        return []  # routing being unavailable is not worth failing the planner for
    if not isinstance(payload, dict) or payload.get("code") != "Ok":
        return []
    routes: list[Candidate] = []
    for route in payload.get("routes", []):
        geometry = [
            (float(p[1]), float(p[0])) for p in (route.get("geometry") or {}).get("coordinates", [])
            if isinstance(p, list) and len(p) == 2
        ]
        if len(geometry) >= 2:
            routes.append((geometry, float(route.get("duration") or 0.0)))
    return routes


def _client() -> httpx.AsyncClient:
    settings = get_journey_settings()
    return httpx.AsyncClient(timeout=settings.osrm_timeout_seconds, headers={"User-Agent": USER_AGENT},
                             transport=transport)


def _side_waypoint(origin: Point, destination: Point, bend: float) -> Point:
    """A point to one side of the direct line, used to force a different street."""
    mid = ((origin[0] + destination[0]) / 2, (origin[1] + destination[1]) / 2)
    normal = (-(destination[1] - origin[1]), destination[0] - origin[0])
    return (mid[0] + normal[0] * bend, mid[1] + normal[1] * bend)


def _is_distinct(candidate: list[Point], existing: list[Candidate]) -> bool:
    """Keep a route only if it is materially different (length differs by >5%)."""
    length = path_length_m(candidate)
    return all(not (other := path_length_m(g)) or abs(length - other) / other >= 0.05 for g, _ in existing)


async def fetch_candidates(origin: Point, destination: Point, mode: str, region: str = "lk") -> list[Candidate]:
    """Up to three street routes, or [] when OSRM cannot be reached.

    OSRM rarely returns alternatives on short trips, so further routes are
    requested through a waypoint to either side. Those are still real street
    routes, not drawn lines.
    """
    base_url = router_for(region, mode).base_url
    if not base_url:
        return []
    async with _client() as client:
        routes = await _osrm(client, [origin, destination], mode, alternatives=True, base_url=base_url)
        if not routes:
            return []
        for bend in (0.25, -0.25, 0.45):
            if len(routes) >= 3:
                break
            for candidate in await _osrm(client, [origin, _side_waypoint(origin, destination, bend), destination],
                                         mode, alternatives=False, base_url=base_url):
                if _is_distinct(candidate[0], routes):
                    routes.append(candidate)
    return routes


def fallback_candidates(origin: Point, destination: Point) -> list[Candidate]:
    """Bent lines, used only when OSRM is unreachable. Never real directions."""
    normal = (-(destination[1] - origin[1]), destination[0] - origin[0])
    routes: list[Candidate] = []
    for bend in (0.0, 0.22, -0.3):
        points = []
        for step in range(7):
            t = step / 6
            offset = bend * 4 * t * (1 - t)
            points.append((origin[0] + (destination[0] - origin[0]) * t + normal[0] * offset,
                           origin[1] + (destination[1] - origin[1]) * t + normal[1] * offset))
        routes.append((points, 0.0))
    return routes


def _metres_to_degrees(latitude: float, north_m: float, east_m: float) -> Point:
    return north_m / 111_320.0, east_m / (111_320.0 * max(0.2, float(np.cos(np.radians(latitude)))))


def avoidance_waypoints(geometry: list[Point], areas: list[HotspotArea], clearance: float, side: int,
                        max_points: int = 3) -> list[Point]:
    """Points that step sideways off the path around each area it enters.

    Perpendicular to the path's own heading, not along the line from the area's
    centre: where a road runs through an area, the latter pushes the waypoint
    further down the same road and OSRM snaps it straight back.
    """
    waypoints: list[Point] = []
    for area in areas:
        centre = _centre(area)
        index = min(range(len(geometry)), key=lambda i: haversine_m(geometry[i], centre))
        if haversine_m(geometry[index], centre) > area.radius_m:
            continue
        before, after = geometry[max(0, index - 1)], geometry[min(len(geometry) - 1, index + 1)]
        heading = (after[0] - before[0], after[1] - before[1])
        norm = float(np.hypot(*heading)) or 1.0
        perpendicular = (-heading[1] / norm, heading[0] / norm) if any(heading) else (1.0, 0.0)
        offset_m = area.radius_m * clearance + 200.0
        d_lat, d_lng = _metres_to_degrees(centre[0], perpendicular[0] * offset_m * side,
                                          perpendicular[1] * offset_m * side)
        waypoints.append((centre[0] + d_lat, centre[1] + d_lng))
    return waypoints[:max_points]


async def find_clear_route(origin: Point, destination: Point, candidates: list[Candidate],
                           areas: list[HotspotArea], mode: str, region: str = "lk") -> Candidate | None:
    """Route around every avoidable area, widening the berth each attempt.

    A few attempts, then give up: a clear route may simply not exist, which is
    an honest answer. Both sides of the road are tried; one may be the sea.
    """
    base_url = router_for(region, mode).base_url
    attempt = min(candidates, key=lambda c: path_length_m(c[0]))[0]
    async with _client() as client:
        for clearance in (1.2, 2.0, 3.0):
            for side in (1, -1):
                waypoints = avoidance_waypoints(attempt, areas, clearance, side)
                if not waypoints:
                    return None
                found = await _osrm(client, [origin, *waypoints, destination], mode, alternatives=False,
                                    base_url=base_url)
                if found and not score_route(found[0][0], areas)[1]:
                    return found[0]
    return None


# --- comparison ---------------------------------------------------------------------------------

def _duration_s(geometry: list[Point], osrm_duration_s: float, mode: str, street_network: bool,
                foot_profile: bool) -> int:
    distance = path_length_m(geometry)
    if mode == "drive":
        if street_network and osrm_duration_s > 0:
            return int(osrm_duration_s)
        return int(distance / FALLBACK_DRIVING_SPEED_MPS)
    # The public OSRM has no pedestrian profile, so walking time is derived
    # from distance unless a real foot profile is configured.
    if street_network and osrm_duration_s > 0 and foot_profile:
        return int(osrm_duration_s)
    return int(distance / WALKING_SPEED_MPS)


def detour_limit_s(fastest_s: int) -> int:
    return int(min(max(MIN_DETOUR_S, fastest_s * DETOUR_SHARE), MAX_DETOUR_S))


def within_reach(candidates: list[Candidate], mode: str, *, street_network: bool = True,
                 foot_profile: bool | None = None) -> list[Candidate]:
    """The candidates short enough to offer, beside the fastest of them."""
    if foot_profile is None:
        foot_profile = get_journey_settings().osrm_foot_profile_available
    times = [_duration_s(g, d, mode, street_network, foot_profile) for g, d in candidates]
    if not times:
        return []
    longest = min(times) + detour_limit_s(min(times))
    return [c for c, time in zip(candidates, times, strict=True) if time <= longest]


def compare_routes(candidates: list[Candidate], areas: list[HotspotArea], mode: str, *,
                   avoidable: list[HotspotArea] | None = None, street_network: bool = True,
                   # EXTRA TIME LIMIT (removed for now): max_extra_seconds: int | None = None,
                   foot_profile: bool | None = None) -> Comparison:
    """Score every candidate. Reported exposure comes first.

    * routes longer than the fastest by more than ``detour_limit_s`` are dropped;
    * of the rest, only those passing the fewest avoidable reported areas may be
      chosen (``allowed_ids``);
    * when those pass none there is nothing to weigh: the quickest of them is
      the only choice;
    * recommended: the rules' choice among them, named when it is not the
      fastest route. Route Risk may pick another allowed route.
    * clear: the chosen route enters no avoidable area although the fastest does.
    """
    avoidable_areas = areas if avoidable is None else avoidable
    if foot_profile is None:
        foot_profile = get_journey_settings().osrm_foot_profile_available
    scored: list[ScoredRoute] = []
    for index, (geometry, osrm_duration) in enumerate(candidates[:4]):
        exposure, passed = score_route(geometry, areas)
        avoid_score, avoid_passed = score_route(geometry, avoidable_areas)
        scored.append(ScoredRoute(
            id=f"route-{index + 1}", role="alternative",
            duration_s=_duration_s(geometry, osrm_duration, mode, street_network, foot_profile),
            distance_m=round(path_length_m(geometry), 1), geometry=geometry,
            exposure_score=exposure, hotspots_passed=len(passed),
            incident_categories=sorted({c for a in passed for c in a.incident_categories})[:3],
            safety_concerns=sorted({c for a in passed for c in a.safety_concerns})[:3],
            extra_duration_s=0, avoidable_score=avoid_score, avoidable_passed=len(avoid_passed),
        ))
    if not scored:
        return Comparison([], None, None, None)

    quickest_s = min(r.duration_s for r in scored)
    longest = quickest_s + detour_limit_s(quickest_s)
    offered = [r for r in scored if r.duration_s <= longest]
    left_out = min(r.avoidable_passed for r in scored) < min(r.avoidable_passed for r in offered)
    # Numbered as offered, so the app never shows a gap.
    scored = [replace(r, id=f"route-{index + 1}") for index, r in enumerate(offered)]

    fastest = min(scored, key=lambda r: r.duration_s)
    scored = [replace(r, role="fastest" if r.id == fastest.id else r.role,
                      extra_duration_s=max(0, r.duration_s - fastest.duration_s)) for r in scored]
    fastest = next(r for r in scored if r.id == fastest.id)
    # Areas every route must cross (around the start or end) cannot tell routes
    # apart, so they are left out of the ranking.
    fewest = min(r.avoidable_passed for r in scored)
    safest = [r for r in scored if r.avoidable_passed == fewest]
    if fewest == 0:
        best = min(safest, key=lambda r: r.duration_s)
        allowed = (best.id,)
    else:
        best = min(safest, key=lambda r: (r.avoidable_score, r.duration_s))
        allowed = tuple(r.id for r in safest)
    # EXTRA TIME LIMIT (removed for now): when it returns, a traveller's limit
    # replaces ``detour_limit_s`` above.

    if best.id == fastest.id:
        return Comparison(scored, None, best.id, None, fastest_clear=fewest == 0, allowed_ids=allowed,
                          long_detour_left_out=left_out)
    scored = [replace(r, role="avoids-all" if fewest == 0 else "lower-exposure") if r.id == best.id else r
              for r in scored]
    return Comparison(scored, best.id, best.id, best.id if fewest == 0 else None, allowed_ids=allowed,
                      long_detour_left_out=left_out)
