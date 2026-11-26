"""Owner A: eligible-report reads, DBSCAN clustering and the published hotspot map."""

from datetime import UTC, datetime

from starlette.concurrency import run_in_threadpool

from app.modules.hotspots import area_names
from app.modules.hotspots.clustering import (
    Cluster,
    EligibleReport,
    find_hotspots,
    overall_evidence,
)
from app.modules.hotspots.repository import MapDataError, fetch_eligible, uses_synthetic_data
from app.modules.hotspots.schemas import Hotspot, HotspotCell, HotspotsResponse
from app.shared.schemas.common import Coordinates
from app.shared.schemas.hotspots import MIN_REPORTS_PER_HOTSPOT, HotspotArea, HotspotQuery

MIN_REPORTS: int = MIN_REPORTS_PER_HOTSPOT

__all__ = ["MIN_REPORTS", "MapDataError", "cluster_hotspots", "hotspot_areas", "list_hotspots"]


def cluster_hotspots(
    points: list[Coordinates], min_reports: int = MIN_REPORTS,
    *, country: str = "lk", region: str = "lk",
) -> list[HotspotCell]:
    """Deterministic DBSCAN tool over already-coarsened points.

    The three-report floor cannot be lowered, even when the caller asks.
    """
    if isinstance(min_reports, bool) or not isinstance(min_reports, int) or min_reports < MIN_REPORTS:
        raise ValueError("Hotspots require at least three reports")
    reports = [EligibleReport(latitude=p.lat, longitude=p.lng, time_period="unknown", age_days=0) for p in points]
    clusters, _ = find_hotspots(reports)
    return [
        HotspotCell(
            country=country, region=region, cell_id=c.id,
            center=Coordinates(lat=c.latitude, lng=c.longitude),
            report_count=c.report_count, radius_m=c.radius_m,
        )
        for c in clusters if c.report_count >= min_reports
    ]


async def _clusters(query: HotspotQuery) -> tuple[list[Cluster], int]:
    reports = await run_in_threadpool(fetch_eligible, query)
    return find_hotspots(reports)


async def hotspot_areas(query: HotspotQuery) -> list[HotspotArea]:
    """The HotspotSource handed to journeys for route scoring. Raises MapDataError."""
    clusters, _ = await _clusters(query)
    return [
        HotspotArea(
            id=c.id, center=Coordinates(lat=c.latitude, lng=c.longitude), radius_m=c.radius_m,
            report_count=c.report_count, intensity=c.intensity,
            weight=c.mean_confidence if c.mean_confidence is not None else 1.0,
            incident_categories=c.incident_categories, safety_concerns=c.safety_concerns,
        )
        for c in clusters
    ]


async def list_hotspots(query: HotspotQuery) -> HotspotsResponse:
    clusters, suppressed = await _clusters(query)
    names = await area_names.area_names([(c.latitude, c.longitude) for c in clusters])
    return HotspotsResponse(
        generated_at=datetime.now(UTC),
        country=query.country,
        window_days=query.window_days,
        min_reports_per_hotspot=MIN_REPORTS,
        suppressed_area_count=suppressed,
        evidence_level=overall_evidence(clusters),
        data_source="synthetic" if uses_synthetic_data() else "database",
        hotspots=[
            Hotspot(
                id=c.id, center=Coordinates(lat=c.latitude, lng=c.longitude), area_name=name,
                radius_m=c.radius_m, report_count=c.report_count, intensity=c.intensity,
                top_incident_categories=c.incident_categories, top_safety_concerns=c.safety_concerns,
                peak_time_period=c.peak_time_period,  # type: ignore[arg-type]
                most_recent_report_days_ago=c.most_recent_report_days_ago,
                mean_confidence=c.mean_confidence, evidence_level=c.evidence_level,
            )
            for c, name in zip(clusters, names, strict=True)
        ],
    )
