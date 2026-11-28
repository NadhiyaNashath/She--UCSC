"""Owner A: DBSCAN clustering of eligible, coarsened reports into publishable areas.

Ported from the previous safety-map module, adapted to the new privacy design:
report locations now arrive as ~1 km spherical-bands-v1 cell centres
(``hotspot_eligible_reports``), never raw points. So:

* many reports share one exact centre, and DBSCAN's ``min_samples`` of 3 is
  the publication floor, so an area too small to publish is never formed;
* ``eps`` joins edge-adjacent cells (~1.0 km apart) but not diagonal ones
  (~1.41 km), so an area cannot snake across a city one corner at a time;
* the published radius is never below half a cell, because the data cannot
  say where inside a cell a report was.

Haversine metric, so ``eps`` is a real ground distance at every latitude.
Nothing here publishes a report. Only aggregates leave this module.
"""

from collections import Counter
from dataclasses import dataclass

import numpy as np
from sklearn.cluster import DBSCAN

from app.shared.schemas.hotspots import (
    MIN_HOTSPOT_RADIUS_M,
    MIN_REPORTS_PER_HOTSPOT,
    EvidenceLevel,
)

EARTH_RADIUS_M = 6_371_008.8

# Edge-adjacent spherical-bands-v1 centres are ~1,000 m apart; diagonal ones
# ~1,414 m. 1,100 m joins the first and never the second.
CLUSTER_EPS_M = 1_100.0

# A few stray reports in neighbouring cells can chain onto a busy one and stretch
# its circle across a district. Past this radius such an area is redrawn.
MAX_AREA_RADIUS_M = 1_500.0
# Single stray reports are enough to redraw an area already past this radius.
STRAY_AREA_RADIUS_M = 1_000.0

# Half a cell: the furthest a report can be from its own cell centre along an axis.
HALF_CELL_M = 500.0

# Published centres are rounded (~110 m) on top of the grid quantisation.
CENTRE_DECIMALS = 3

# A month-old report counts for half.
RECENCY_HALF_LIFE_DAYS = 30.0

# Until Incident Analysis stores a severity/confidence for a report, it is
# weighted neutrally rather than guessed at.
NEUTRAL_SEVERITY = 0.5
SEVERITY_WEIGHTS = {"low": 0.35, "medium": 0.65, "high": 1.0}

# Moderate evidence needs a handful of reports the analysis read clearly.
MODERATE_MIN_REPORTS = 6
MODERATE_MIN_CONFIDENCE = 0.6


@dataclass(frozen=True, slots=True)
class EligibleReport:
    """One eligible report at its coarse cell centre. Never published."""

    latitude: float
    longitude: float
    time_period: str
    age_days: int
    # From the report's analysis. Absent for synthetic rows that leave them out;
    # the map then shows counts and times only, without categories.
    incident_category: str | None = None
    safety_concern: str | None = None
    severity: str | None = None
    confidence: float | None = None
    region: str | None = None


@dataclass(frozen=True, slots=True)
class Cluster:
    """An aggregated area, ready to publish."""

    id: str
    latitude: float
    longitude: float
    radius_m: float
    report_count: int
    intensity: float
    incident_categories: list[str]
    safety_concerns: list[str]
    peak_time_period: str | None
    most_recent_report_days_ago: int
    # None when no report in the area has an AI confidence yet.
    mean_confidence: float | None
    evidence_level: EvidenceLevel
    # Where the area is stored: the most common region of its reports and the
    # grid cell of its published centre.
    region: str = "unknown"
    cell_id: str = ""


def haversine_m(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lon1, lat2, lon2 = np.radians([a[0], a[1], b[0], b[1]])
    h = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    return float(2 * EARTH_RADIUS_M * np.arcsin(np.sqrt(h)))


def report_weight(report: EligibleReport) -> float:
    """Severity x confidence x recency, each on its own 0-1 scale.

    Confidence weights a report rather than excluding it: a genuine report the
    analysis read poorly (mixed Sinhala-English, say) is discounted, not deleted.
    """
    severity = SEVERITY_WEIGHTS.get(report.severity or "", NEUTRAL_SEVERITY)
    confidence = report.confidence if report.confidence is not None else 0.5
    recency = 0.5 ** (max(0, report.age_days) / RECENCY_HALF_LIFE_DAYS)
    return max(0.05, severity) * max(0.05, confidence) * recency


def evidence_level(report_count: int, mean_confidence: float | None) -> EvidenceLevel:
    if report_count < MIN_REPORTS_PER_HOTSPOT:
        return "insufficient"
    if report_count >= MODERATE_MIN_REPORTS and (mean_confidence or 0) >= MODERATE_MIN_CONFIDENCE:
        return "moderate"
    return "limited"


def overall_evidence(clusters: list[Cluster]) -> EvidenceLevel:
    if not clusters:
        return "insufficient"
    return "moderate" if any(c.evidence_level == "moderate" for c in clusters) else "limited"


_GEOHASH = "0123456789bcdefghjkmnpqrstuvwxyz"


def geohash(latitude: float, longitude: float, precision: int = 6) -> str:
    """Standard geohash; six characters is a cell of about 1.2 x 0.6 km."""
    bounds = [[-180.0, 180.0], [-90.0, 90.0]]
    values = (longitude, latitude)
    code, bits, char = [], 0, 0
    even = True
    while len(code) < precision:
        axis = 0 if even else 1
        middle = sum(bounds[axis]) / 2
        upper = values[axis] >= middle
        bounds[axis][0 if upper else 1] = middle
        char = (char << 1) | int(upper)
        even = not even
        bits += 1
        if bits == 5:
            code.append(_GEOHASH[char])
            bits, char = 0, 0
    return "".join(code)


def _top_values(values: list[str | None], limit: int = 3) -> list[str]:
    """Most common non-empty values. UNCLEAR/unknown say nothing and are dropped."""
    counted = Counter(v for v in values if v and v.upper() not in ("UNCLEAR", "UNKNOWN"))
    return [value for value, _ in counted.most_common(limit)]


def _peak_period(members: list[EligibleReport]) -> str | None:
    periods = [m.time_period for m in members if m.time_period != "unknown"]
    return Counter(periods).most_common(1)[0][0] if periods else None


def _shape(members: list[EligibleReport]) -> tuple[tuple[float, float], float]:
    """An area's weighted centre, and the radius that reaches its furthest report."""
    weights = [report_weight(m) for m in members]
    total = sum(weights)
    centre = (
        sum(m.latitude * w for m, w in zip(members, weights, strict=True)) / total,
        sum(m.longitude * w for m, w in zip(members, weights, strict=True)) / total,
    )
    furthest = max(haversine_m(centre, (m.latitude, m.longitude)) for m in members)
    return centre, float(max(MIN_HOTSPOT_RADIUS_M, round(furthest + HALF_CELL_M)))


def _without_stretch(members: list[EligibleReport]) -> tuple[list[list[EligibleReport]], set[tuple[float, float]]]:
    """The areas one DBSCAN group is published as, and the cells it leaves out.

    A group wider than ``MAX_AREA_RADIUS_M``, or wider than
    ``STRAY_AREA_RADIUS_M`` only because of single stray reports, becomes one area
    per cell holding enough reports to be one on its own. With no such cell it
    stays whole: reports spread thinly along a road are still a pattern worth showing.
    """
    radius = _shape(members)[1]
    if radius <= STRAY_AREA_RADIUS_M:
        return [members], set()
    cells: dict[tuple[float, float], list[EligibleReport]] = {}
    for member in members:
        cells.setdefault((member.latitude, member.longitude), []).append(member)
    busy = [inside for inside in cells.values() if len(inside) >= MIN_REPORTS_PER_HOTSPOT]
    others = [inside for inside in cells.values() if len(inside) < MIN_REPORTS_PER_HOTSPOT]
    strays_only = bool(others) and all(len(inside) == 1 for inside in others)
    if not busy or (radius <= MAX_AREA_RADIUS_M and not strays_only):
        return [members], set()
    return busy, {cell for cell, inside in cells.items() if len(inside) < MIN_REPORTS_PER_HOTSPOT}


def find_hotspots(reports: list[EligibleReport]) -> tuple[list[Cluster], int]:
    """Return publishable clusters and how many were withheld.

    Withheld areas are counted so the map can say areas were held back,
    instead of showing an empty space that reads as safety.
    """
    if len(reports) < MIN_REPORTS_PER_HOTSPOT:
        return [], len({(r.latitude, r.longitude) for r in reports})

    coordinates = np.radians([[r.latitude, r.longitude] for r in reports])
    labels = DBSCAN(
        eps=CLUSTER_EPS_M / EARTH_RADIUS_M,
        min_samples=MIN_REPORTS_PER_HOTSPOT,
        metric="haversine",
    ).fit(coordinates).labels_

    grouped: dict[int, list[EligibleReport]] = {}
    # Places (distinct cells) whose reports were too few to form an area.
    withheld_cells: set[tuple[float, float]] = set()
    for label, report in zip(labels, reports, strict=True):
        if label == -1:
            withheld_cells.add((report.latitude, report.longitude))
            continue
        grouped.setdefault(int(label), []).append(report)

    areas: list[list[EligibleReport]] = []
    for _, members in sorted(grouped.items()):
        published, left_out = _without_stretch(members)
        areas += published
        withheld_cells |= left_out

    totals = [sum(report_weight(m) for m in members) for members in areas]
    busiest = max(totals, default=0.0)

    clusters: list[Cluster] = []
    # Ordered by size so ids are stable for the same data: hotspot-1 is the largest.
    for rank, index in enumerate(sorted(range(len(areas)), key=lambda i: (-len(areas[i]), i)), start=1):
        members = areas[index]
        centre, radius = _shape(members)
        confidences = [m.confidence for m in members if m.confidence is not None]
        mean_confidence = round(sum(confidences) / len(confidences), 2) if confidences else None
        clusters.append(Cluster(
            id=f"hotspot-{rank}",
            latitude=round(centre[0], CENTRE_DECIMALS),
            longitude=round(centre[1], CENTRE_DECIMALS),
            radius_m=radius,
            report_count=len(members),
            intensity=round(min(1.0, totals[index] / busiest), 2) if busiest else 0.0,
            incident_categories=_top_values([m.incident_category for m in members]),
            safety_concerns=_top_values([m.safety_concern for m in members]),
            peak_time_period=_peak_period(members),
            most_recent_report_days_ago=min(max(0, m.age_days) for m in members),
            mean_confidence=mean_confidence,
            evidence_level=evidence_level(len(members), mean_confidence),
            region=(_top_values([m.region for m in members], 1) or ["unknown"])[0],
            cell_id=geohash(round(centre[0], CENTRE_DECIMALS), round(centre[1], CENTRE_DECIMALS)),
        ))

    # Reports that formed no area are evidence held back, not absence of evidence.
    return clusters, len(withheld_cells)
