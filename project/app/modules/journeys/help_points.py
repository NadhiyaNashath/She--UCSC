"""Owner A: places to ask for help near a route, from an OpenStreetMap snapshot.

The snapshot is built by `scripts/extract_help_points.py` and shipped with the
code, so planning never waits on another service. Police stations only for now:
OpenStreetMap carries no reliable opening hours or crowd data, so a shop or
clinic cannot be shown as somewhere help is available.

A help point is a place to ask for help, never a sign that a route has fewer
incidents. Its absence means nothing either: a station may simply be unmapped.
"""

import json
import logging
import math
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

logger = logging.getLogger("safestep.journeys")

DATA_DIR = Path(__file__).parent / "data"
KINDS = ("police",)
# How far from the route a station still counts as on the way.
NEAR_ROUTE_M = 300
# Distances are rounded so the advice and the card can quote the same figure.
ROUND_M = 10
EARTH_RADIUS_M = 6_371_008.8

Point = tuple[float, float]  # (lat, lng)


@dataclass(frozen=True)
class HelpPoint:
    id: str
    kind: str
    name: str | None
    name_si: str | None
    name_ta: str | None
    lat: float
    lng: float

    def name_in(self, language: str) -> str | None:
        """The name in the viewer's language when mapped, else the default name."""
        return {"si": self.name_si, "ta": self.name_ta}.get(language) or self.name


@dataclass(frozen=True)
class NearbyHelp:
    point: HelpPoint
    metres_from_route: int
    km_from_start: float


def _text(value: object) -> str | None:
    return value.strip()[:80] or None if isinstance(value, str) else None


@lru_cache(maxsize=8)
def load(country: str) -> tuple[HelpPoint, ...]:
    """The country's snapshot; empty (the feature off) when there is none or it is unreadable."""
    if not country.isalpha():
        return ()
    path = DATA_DIR / f"help_points_{country.lower()}.json"
    if not path.exists():
        return ()
    try:
        rows = json.loads(path.read_text(encoding="utf-8"))["points"]
        points = []
        for row in rows:
            lat, lng = float(row["lat"]), float(row["lon"])
            if row.get("kind") in KINDS and -90 <= lat <= 90 and -180 <= lng <= 180:
                points.append(HelpPoint(str(row["id"]), row["kind"], _text(row.get("name")),
                                        _text(row.get("name_si")), _text(row.get("name_ta")), lat, lng))
        return tuple(points)
    except (OSError, ValueError, TypeError, KeyError):
        logger.warning("help point snapshot unreadable", extra={"job_name": "routing"})
        return ()


def _metres(origin: Point, point: Point) -> tuple[float, float]:
    """Local flat projection around origin; plenty for a few kilometres."""
    scale = math.pi / 180 * EARTH_RADIUS_M
    return ((point[1] - origin[1]) * scale * math.cos(math.radians(origin[0])),
            (point[0] - origin[0]) * scale)


def _closest(geometry: list[Point], target: Point) -> tuple[float, float]:
    """(Shortest distance from target to the route, how far along the route that is), in metres."""
    best, along_at_best, along = math.inf, 0.0, 0.0
    previous = _metres(target, geometry[0])
    for point in geometry[1:]:
        current = _metres(target, point)
        dx, dy = current[0] - previous[0], current[1] - previous[1]
        length_sq = dx * dx + dy * dy
        share = 0.0 if length_sq == 0 else max(0.0, min(1.0, -(previous[0] * dx + previous[1] * dy) / length_sq))
        gap = math.hypot(previous[0] + share * dx, previous[1] + share * dy)
        if gap < best:
            best, along_at_best = gap, along + share * math.sqrt(length_sq)
        along += math.sqrt(length_sq)
        previous = current
    return best, along_at_best


def near_route(geometry: list[Point], country: str, within_m: float = NEAR_ROUTE_M) -> list[NearbyHelp]:
    """Help points within `within_m` of the route, in the order they are passed."""
    points = load(country)
    if len(geometry) < 2 or not points:
        return []
    lats, lngs = [p[0] for p in geometry], [p[1] for p in geometry]
    pad_lat = within_m / 111_000
    pad_lng = pad_lat / max(0.2, math.cos(math.radians(sum(lats) / len(lats))))
    found = []
    for point in points:
        if not (min(lats) - pad_lat <= point.lat <= max(lats) + pad_lat
                and min(lngs) - pad_lng <= point.lng <= max(lngs) + pad_lng):
            continue
        gap, along = _closest(geometry, (point.lat, point.lng))
        if gap <= within_m:
            found.append(NearbyHelp(point, int(round(gap / ROUND_M) * ROUND_M), round(along / 1000, 1)))
    return sorted(found, key=lambda help_point: (help_point.km_from_start, help_point.metres_from_route))
