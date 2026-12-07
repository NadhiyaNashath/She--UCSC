"""Owner A: OSRM candidate routes and route-exposure scoring (deterministic tools).

Exposure is a relative indicator of
how much of a route runs near areas with reported incidents. It is never a
safety score: advice built on it says "lowest reported exposure", never "safe".

Coordinates are (lat, lng) tuples inside this file. OSRM's lng,lat order and
GeoJSON [lng, lat] arrays are converted once, at the edge.
"""

from dataclasses import dataclass, field, replace
from itertools import pairwise
from typing import Literal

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
# The extra time a traveller accepts, to pass fewer reported areas: a share of
# the fastest route, within a floor and a ceiling (seconds) for each mode.
# "any" has no limit. Starting values, to be adjusted from real trips.
ExtraTime = Literal["default", "more", "any"]
EXTRA_TIME_LIMITS: dict[str, tuple[float, dict[str, tuple[int, int]]]] = {
    "default": (0.3, {"walk": (5 * 60, 15 * 60), "drive": (5 * 60, 10 * 60)}),
    "more": (0.6, {"walk": (10 * 60, 30 * 60), "drive": (10 * 60, 20 * 60)}),
}
# Routes this close in time are alternatives worth showing, and comparing.
CLOSE_ALTERNATIVE_S = 5 * 60
# A traveller gets this many routes to choose from when the streets allow. Those
# added for choice alone take at most this share longer than the fastest.
SHOWN_CHOICES = 3
MAX_CHOICE_SLOWER_SHARE = 0.5
# Driving: a bypass can add many kilometres in a few minutes (not applied to "any").
MAX_DRIVE_DISTANCE_RATIO = 1.5
# Street routes asked for, and the most that are shown.
MAX_CANDIDATES = 6
MAX_ROUTES = 4
# Two routes sharing this much of their path are the same route to a traveller.
DUPLICATE_OVERLAP = 0.8
DUPLICATE_DISTANCE_M = 60.0
# A longer route is also worth weighing when it runs at least this much less
# distance inside reported areas than any quicker route shown.
LESS_INSIDE_SHARE = 1 / 3
# How far to each side of the direct line further routes are asked for, as a
# share of its length. The small steps find streets close by, and are asked for
# only when there are too few routes to choose from.
SIDE_BENDS = (0.15, -0.15, 0.3, -0.3, 0.45)
NEARBY_BENDS = (0.06, -0.06)
# Ways round a reported area, each tried on both sides: how wide a berth (in radii)
# and where the points sit around it (degrees from straight ahead; 90 is level with
# its centre). Near ones clip less of it; the wide one goes clear.
DETOUR_SHAPES: tuple[tuple[float, tuple[int, ...]], ...] = ((1.15, (90, 45)), (1.8, (135, 90, 45)), (3.0, (90,)))
# A detour retracing more of itself than this has gone up a side road and back.
MAX_RETRACED_M = 300.0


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
    # What the route agent weighs: how far the route runs inside reported areas,
    # and aggregates of those areas.
    inside_m: float = 0.0
    reports_passed: int = 0
    newest_report_days: int | None = None
    peak_periods: list[str] = field(default_factory=list)
    # Each area it enters, for the route agent's tools.
    areas: list["PassedArea"] = field(default_factory=list)
    # Needs more than the extra time chosen: shown only for the traveller to weigh.
    beyond_extra_time: bool = False


@dataclass(frozen=True, slots=True)
class PassedArea:
    """Aggregates of one reported area along a route; ``label`` is the same on every route."""

    label: str
    report_count: int
    incident_categories: list[str]
    safety_concerns: list[str]
    usual_time: str | None
    newest_report_days: int | None
    inside_m: float


@dataclass(frozen=True, slots=True)
class HiddenRoute:
    """A route passing fewer areas that needs more extra time than was chosen."""

    extra_duration_s: int
    # The smallest choice that would show it.
    extra_time: ExtraTime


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
    hidden: HiddenRoute | None = None
    # The extra seconds each limited choice allows on this trip.
    extra_limits_s: dict[str, int] = field(default_factory=dict)
    # Every route she may be suggested enters an avoidable reported area, and no
    # route avoiding them is shown or held back for more extra time.
    all_exposed: bool = False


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


# No country uses it, so it always gets the default (shared) instance.
SHARED_REGION = ""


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


def _overlap(route: list[Point], other: list[Point]) -> float:
    """The share of one route that runs alongside the other."""
    a, b = np.radians(_resample(route)[::4]), np.radians(_resample(other))
    scale = np.cos(a[:, 0].mean())
    north = a[:, None, 0] - b[None, :, 0]
    east = (a[:, None, 1] - b[None, :, 1]) * scale
    nearest = np.sqrt(north ** 2 + east ** 2).min(axis=1) * EARTH_RADIUS_M
    return float((nearest <= DUPLICATE_DISTANCE_M).mean())


def _is_distinct(candidate: list[Point], existing: list[Candidate]) -> bool:
    """Keep a route only if it takes materially different streets."""
    return all(_overlap(candidate, g) < DUPLICATE_OVERLAP for g, _ in existing)


async def fetch_candidates(origin: Point, destination: Point, mode: str, region: str = "lk") -> list[Candidate]:
    """Up to ``MAX_CANDIDATES`` street routes, or [] when OSRM cannot be reached.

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
        # One after another: the public demo server is not for bursts.
        for bend in SIDE_BENDS:
            if len(routes) >= MAX_CANDIDATES:
                break
            for candidate in await _osrm(client, [origin, _side_waypoint(origin, destination, bend), destination],
                                         mode, alternatives=False, base_url=base_url):
                if _is_new_street_route(candidate[0], routes):
                    routes.append(candidate)
    return routes


async def add_nearby(origin: Point, destination: Point, candidates: list[Candidate], mode: str,
                     region: str = "lk") -> list[Candidate]:
    """The candidates, plus distinct routes over streets close to the direct line."""
    base_url = router_for(region, mode).base_url
    routes = list(candidates)
    async with _client() as client:
        for bend in NEARBY_BENDS:
            for candidate in await _osrm(client, [origin, _side_waypoint(origin, destination, bend), destination],
                                         mode, alternatives=False, base_url=base_url):
                if _is_new_street_route(candidate[0], routes):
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
                        angles: tuple[int, ...] = (90,), max_areas: int = 3) -> list[Point]:
    """Points beside each area the path enters, to one side of it, in travel order.

    Placed from the path's own heading through the area, not along the line from
    the area's centre: where a road runs through an area, the latter pushes the
    point further down the same road and OSRM snaps it straight back.
    """
    entered: list[tuple[int, HotspotArea]] = []
    for area in areas:
        centre = _centre(area)
        index = min(range(len(geometry)), key=lambda i: haversine_m(geometry[i], centre))
        if haversine_m(geometry[index], centre) <= area.radius_m:
            entered.append((index, area))
    waypoints: list[Point] = []
    for index, area in sorted(entered, key=lambda e: e[0])[:max_areas]:
        centre = _centre(area)
        first = last = index
        while first > 0 and haversine_m(geometry[first], centre) <= area.radius_m:
            first -= 1
        while last < len(geometry) - 1 and haversine_m(geometry[last], centre) <= area.radius_m:
            last += 1
        shrink = max(0.2, float(np.cos(np.radians(centre[0]))))
        north, east = geometry[last][0] - geometry[first][0], (geometry[last][1] - geometry[first][1]) * shrink
        norm = float(np.hypot(north, east))
        north, east = (north / norm, east / norm) if norm else (1.0, 0.0)
        reach = area.radius_m * clearance + 200.0
        for angle in sorted(angles, reverse=True):  # behind, level, ahead
            along, across = float(np.cos(np.radians(angle))), float(np.sin(np.radians(angle))) * side
            d_lat, d_lng = _metres_to_degrees(centre[0], reach * (along * north - across * east),
                                              reach * (along * east + across * north))
            waypoints.append((centre[0] + d_lat, centre[1] + d_lng))
    return waypoints


def _retraced_m(geometry: list[Point]) -> float:
    """How much of a path is covered again in the opposite direction."""
    seen: set[tuple[Point, Point]] = set()
    total = 0.0
    for a, b in pairwise(geometry):
        if (b, a) in seen:
            total += haversine_m(a, b)
        seen.add((a, b))
    return total


def _is_new_street_route(candidate: list[Point], existing: list[Candidate]) -> bool:
    """Different streets, and not just up a side road to a waypoint and back."""
    return _is_distinct(candidate, existing) and _retraced_m(candidate) <= MAX_RETRACED_M


async def find_detours(origin: Point, destination: Point, candidates: list[Candidate],
                       areas: list[HotspotArea], mode: str, region: str = "lk") -> list[Candidate]:
    """Street routes round, or less far into, the areas on the shortest candidate.

    A few shapes on both sides (one may be the sea). There may be no clear way,
    which is an honest answer; a route that merely clips an area is still found.
    """
    base_url = router_for(region, mode).base_url
    attempt = min(candidates, key=lambda c: path_length_m(c[0]))[0]
    detours: list[Candidate] = []
    async with _client() as client:
        for clearance, angles in DETOUR_SHAPES:
            for side in (1, -1):
                waypoints = avoidance_waypoints(attempt, areas, clearance, side, angles)
                if not waypoints:
                    return detours
                found = await _osrm(client, [origin, *waypoints, destination], mode, alternatives=False,
                                    base_url=base_url)
                if found and _retraced_m(found[0][0]) <= MAX_RETRACED_M:
                    detours.append(found[0])
    return detours


def add_detours(candidates: list[Candidate], detours: list[Candidate], areas: list[HotspotArea],
                mode: str) -> list[Candidate]:
    """The candidates, plus every detour that offers something they do not.

    A detour usually shares most of its streets with another route, so it is kept
    when it passes fewer areas or runs much less distance inside than the routes
    it resembles, or replaces those it beats on every count.
    """
    def measure(route: Candidate) -> tuple[int, float, float]:
        length = path_length_m(route[0])
        _, passed = score_route(route[0], areas)
        return (len(passed), _distance_inside_m(route[0], passed, length),
                route[1] if mode == "drive" and route[1] > 0 else length)

    def no_worse(one: tuple[int, float, float], other: tuple[int, float, float]) -> bool:
        return all(a <= b for a, b in zip(one, other, strict=True))

    kept = list(candidates)
    if not kept:
        return kept
    fastest = min(kept, key=lambda c: measure(c)[2])
    for detour in sorted(detours, key=measure):
        mine = measure(detour)
        if any(no_worse(measure(route), mine) for route in kept):
            continue
        similar = [route for route in kept if not _is_distinct(detour[0], [route])]
        beaten = [route for route in similar if route is not fastest and no_worse(mine, measure(route))]
        much_better = all(mine[0] < theirs[0] or mine[1] < theirs[1] * (1 - LESS_INSIDE_SHARE)
                          for theirs in map(measure, similar))
        if similar and not much_better and len(beaten) < len(similar):
            continue
        kept = [route for route in kept if route not in beaten] + [detour]
    return kept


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


def extra_limit_s(choice: str, mode: str, fastest_s: int) -> int | None:
    """The most extra seconds this choice allows on this trip; None for no limit."""
    if choice == "any":
        return None
    share, bounds = EXTRA_TIME_LIMITS[choice]
    low, high = bounds[mode]
    return int(min(max(low, fastest_s * share), high))


def _within(choice: str, mode: str, duration_s: int, distance_m: float,
            fastest_s: int, fastest_m: float) -> bool:
    limit = extra_limit_s(choice, mode, fastest_s)
    if limit is None:
        return True
    if mode == "drive" and distance_m > fastest_m * MAX_DRIVE_DISTANCE_RATIO:
        return False
    return duration_s - fastest_s <= limit


def within_reach(candidates: list[Candidate], mode: str, *, extra_time: str = "default",
                 street_network: bool = True, foot_profile: bool | None = None) -> list[Candidate]:
    """The candidates within the traveller's extra time of the fastest."""
    if foot_profile is None:
        foot_profile = get_journey_settings().osrm_foot_profile_available
    measured = [(c, _duration_s(c[0], c[1], mode, street_network, foot_profile), path_length_m(c[0]))
                for c in candidates]
    if not measured:
        return []
    _, fastest_s, fastest_m = min(measured, key=lambda m: m[1])
    return [c for c, time, length in measured if _within(extra_time, mode, time, length, fastest_s, fastest_m)]


def _distance_inside_m(geometry: list[Point], areas: list[HotspotArea], length: float) -> float:
    samples = _resample(geometry)
    if not samples or not areas:
        return 0.0
    inside = sum(any(haversine_m(s, _centre(a)) <= a.radius_m for a in areas) for s in samples)
    return round(length * inside / len(samples), 1)


def _offer(scored: list[ScoredRoute], mode: str, extra_time: str) -> list[ScoredRoute]:
    """The routes worth showing: the fastest, close alternatives, and longer ones
    only when, against every quicker route shown, they pass fewer reported areas,
    or no more of them while running much less distance inside."""
    fastest = min(scored, key=lambda r: r.duration_s)
    offered, fewest, inside = [fastest], fastest.avoidable_passed, fastest.inside_m
    for route in sorted(scored, key=lambda r: r.duration_s):
        if route is fastest or not _within(extra_time, mode, route.duration_s, route.distance_m,
                                           fastest.duration_s, fastest.distance_m):
            continue
        much_less = route.avoidable_passed <= fewest and route.inside_m < inside * (1 - LESS_INSIDE_SHARE)
        if (route.duration_s - fastest.duration_s <= CLOSE_ALTERNATIVE_S or route.avoidable_passed < fewest
                or much_less):
            offered.append(route)
            fewest, inside = min(fewest, route.avoidable_passed), min(inside, route.inside_m)
    if len(offered) > MAX_ROUTES:
        best = min(offered, key=lambda r: (r.avoidable_passed, r.duration_s))
        keep = [fastest] if best is fastest else [fastest, best]
        rest = sorted((r for r in offered if r not in keep), key=lambda r: (r.avoidable_passed, r.duration_s))
        offered = keep + rest[:MAX_ROUTES - len(keep)]
    return [r for r in scored if r in offered]  # candidate order


def _near_enough_to_show(route: ScoredRoute, fastest: ScoredRoute, mode: str) -> bool:
    """Short enough to show for choice, whatever extra time was chosen."""
    return route.duration_s <= fastest.duration_s * (1 + MAX_CHOICE_SLOWER_SHARE) and (
        mode != "drive" or route.distance_m <= fastest.distance_m * MAX_DRIVE_DISTANCE_RATIO)


def _longer_clear_route(scored: list[ScoredRoute], offered: list[ScoredRoute], mode: str) -> ScoredRoute | None:
    """When every offered route enters a reported area, the quickest near enough
    that enters none. It needs more extra time than chosen, so it is shown but
    not recommended."""
    if min(r.avoidable_passed for r in offered) == 0:
        return None
    fastest = min(scored, key=lambda r: r.duration_s)
    clear = [r for r in scored if r.avoidable_passed == 0 and _near_enough_to_show(r, fastest, mode)]
    return min(clear, key=lambda r: r.duration_s, default=None)


def _extra_choices(scored: list[ScoredRoute], offered: list[ScoredRoute], mode: str,
                   room: int) -> list[ScoredRoute]:
    """Up to ``room`` further routes shown so there is a choice, fewest reported
    areas first. They are never recommended. One passing fewer areas than any
    offered is not one of these: see ``_longer_clear_route`` and ``_hidden``.
    """
    fastest = min(scored, key=lambda r: r.duration_s)
    fewest = min(r.avoidable_passed for r in offered)
    spare = [r for r in scored
             if r not in offered and r.avoidable_passed >= fewest and _near_enough_to_show(r, fastest, mode)]
    spare.sort(key=lambda r: (r.avoidable_passed, r.duration_s))
    return spare[:max(0, room)]


def _hidden(scored: list[ScoredRoute], offered: list[ScoredRoute], mode: str,
            extra_time: str) -> HiddenRoute | None:
    fastest = min(scored, key=lambda r: r.duration_s)
    fewest = min(r.avoidable_passed for r in offered)

    def within(choice: str, route: ScoredRoute) -> bool:
        return _within(choice, mode, route.duration_s, route.distance_m, fastest.duration_s, fastest.distance_m)

    beyond = [r for r in scored if r.avoidable_passed < fewest and not within(extra_time, r)]
    if not beyond:
        return None
    route = min(beyond, key=lambda r: r.duration_s)
    return HiddenRoute(route.duration_s - fastest.duration_s,
                       "more" if extra_time == "default" and within("more", route) else "any")


def compare_routes(candidates: list[Candidate], areas: list[HotspotArea], mode: str, *,
                   avoidable: list[HotspotArea] | None = None, street_network: bool = True,
                   extra_time: str = "default", foot_profile: bool | None = None) -> Comparison:
    """Score every candidate, then narrow the choice. Reported areas come first.

    * weighed (``_offer``): the fastest, routes within ``CLOSE_ALTERNATIVE_S`` of
      it, and longer ones within the traveller's extra time that pass fewer areas
      or run much less distance inside them;
    * shown: those, a longer route entering no avoidable area when none of them
      does (``_longer_clear_route``), and further routes for choice
      (``_extra_choices``);
    * may be chosen (``allowed_ids``): every weighed route passing the fewest
      avoidable areas. When they pass none there is nothing to weigh: only the
      quickest;
    * recommended: the quickest allowed route, named when it is not the fastest.
      Route Risk may pick another allowed route.
    * clear: the recommended route enters no avoidable area although the fastest
      does, or the longer route shown that enters none.
    """
    avoidable_areas = areas if avoidable is None else avoidable
    if foot_profile is None:
        foot_profile = get_journey_settings().osrm_foot_profile_available
    scored: list[ScoredRoute] = []
    for index, (geometry, osrm_duration) in enumerate(candidates):
        exposure, passed = score_route(geometry, areas)
        avoid_score, avoid_passed = score_route(geometry, avoidable_areas)
        length = path_length_m(geometry)
        scored.append(ScoredRoute(
            id=f"candidate-{index}", role="alternative",
            duration_s=_duration_s(geometry, osrm_duration, mode, street_network, foot_profile),
            distance_m=round(length, 1), geometry=geometry,
            exposure_score=exposure, hotspots_passed=len(passed),
            incident_categories=sorted({c for a in passed for c in a.incident_categories})[:3],
            safety_concerns=sorted({c for a in passed for c in a.safety_concerns})[:3],
            extra_duration_s=0, avoidable_score=avoid_score, avoidable_passed=len(avoid_passed),
            inside_m=_distance_inside_m(geometry, passed, length),
            reports_passed=sum(a.report_count for a in passed),
            newest_report_days=min((a.most_recent_report_days_ago for a in passed
                                    if a.most_recent_report_days_ago is not None), default=None),
            peak_periods=sorted({a.peak_time_period for a in passed if a.peak_time_period}),
            areas=[PassedArea(f"area-{areas.index(a) + 1}", a.report_count, a.incident_categories,
                              a.safety_concerns, a.peak_time_period, a.most_recent_report_days_ago,
                              _distance_inside_m(geometry, [a], length)) for a in passed],
        ))
    if not scored:
        return Comparison([], None, None, None)

    offered = _offer(scored, mode, extra_time)
    clear = _longer_clear_route(scored, offered, mode)
    if clear is not None and len(offered) == MAX_ROUTES:
        # Make room: the one passing most areas, the slowest of those.
        quickest = min(offered, key=lambda r: r.duration_s)
        spared = max((r for r in offered if r is not quickest), key=lambda r: (r.avoidable_passed, r.duration_s))
        offered = [r for r in offered if r is not spared]
    added = [clear] if clear is not None else []
    hidden = _hidden(scored, offered + added, mode, extra_time)
    extras = _extra_choices(scored, offered, mode, SHOWN_CHOICES - len(offered) - len(added))
    quickest_s = min(r.duration_s for r in offered)
    limits = {choice: extra_limit_s(choice, mode, quickest_s) for choice in EXTRA_TIME_LIMITS}
    shown = [r for r in scored if r in offered or r in added or r in extras]  # candidate order
    # Only these may be recommended.
    weighed = {f"route-{index + 1}" for index, r in enumerate(shown) if r in offered}
    clear_id = next((f"route-{index + 1}" for index, r in enumerate(shown) if r is clear), None)
    # Numbered as shown, so the app never shows a gap.
    scored = [replace(r, id=f"route-{index + 1}") for index, r in enumerate(shown)]

    fastest = min(scored, key=lambda r: r.duration_s)
    scored = [replace(r, role="fastest" if r.id == fastest.id else r.role,
                      extra_duration_s=max(0, r.duration_s - fastest.duration_s),
                      beyond_extra_time=not _within(extra_time, mode, r.duration_s, r.distance_m,
                                                    fastest.duration_s, fastest.distance_m)) for r in scored]
    fastest = next(r for r in scored if r.id == fastest.id)
    # Areas every route must cross (around the start or end) cannot tell routes
    # apart, so they are left out of the ranking.
    fewest = min(r.avoidable_passed for r in scored if r.id in weighed)
    safest = [r for r in scored if r.id in weighed and r.avoidable_passed == fewest]
    best = min(safest, key=lambda r: r.duration_s)
    if fewest == 0:
        allowed = (best.id,)
        lowest = best
    else:
        allowed = tuple(r.id for r in safest)
        # Said of everything shown, so it may name one that is only there for choice.
        lowest = min((r for r in scored if r.avoidable_passed == fewest),
                     key=lambda r: (r.avoidable_score, r.duration_s))

    recommended = None if best.id == fastest.id else best.id
    if recommended is not None:
        scored = [replace(r, role="avoids-all" if fewest == 0 else "lower-exposure") if r.id == best.id else r
                  for r in scored]
    if clear_id is not None:
        # It may still pass an area around the start or destination.
        scored = [replace(r, role="avoids-all" if r.hotspots_passed == 0 else "lower-exposure")
                  if r.id == clear_id else r for r in scored]
        lowest = next(r for r in scored if r.id == clear_id)
    return Comparison(
        scored, recommended, lowest.id, recommended if fewest == 0 else clear_id,
        fastest_clear=recommended is None and fewest == 0, allowed_ids=allowed, hidden=hidden,
        extra_limits_s={k: v for k, v in limits.items() if v is not None},
        all_exposed=fewest > 0 and clear_id is None and hidden is None,
    )
