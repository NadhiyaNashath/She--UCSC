"""Owner A: the published hotspot map.

Areas come from the DBSCAN job's stored snapshot (see job.py). When there is no
usable snapshot (table not created yet, job behind, a report just withdrawn, a
window or region the job does not precompute), the same clustering runs on the
eligible reports directly, so the map is never stale or empty because of it.
"""

import logging
import time
from datetime import UTC, datetime, timedelta

from starlette.concurrency import run_in_threadpool

from app.core.countries import get_country
from app.modules.hotspots import area_names
from app.modules.hotspots.clustering import (
    Cluster,
    EligibleReport,
    find_hotspots,
    overall_evidence,
)
from app.modules.hotspots.job import PRECOMPUTED_WINDOW_DAYS, REFRESH_MINUTES
from app.modules.hotspots.repository import MapDataError, fetch_eligible, uses_synthetic_data
from app.modules.hotspots.schemas import Hotspot, HotspotCell, HotspotsResponse
from app.modules.hotspots.store import HotspotStore, Snapshot, SupabaseHotspotStore
from app.shared.schemas.common import Coordinates
from app.shared.schemas.hotspots import MIN_REPORTS_PER_HOTSPOT, HotspotArea, HotspotQuery

MIN_REPORTS: int = MIN_REPORTS_PER_HOTSPOT
logger = logging.getLogger("safestep.jobs")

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


# A snapshot older than this means the job is not keeping up.
MAX_SNAPSHOT_AGE = timedelta(minutes=REFRESH_MINUTES * 3)
# After a failed read (for example before migration 014), do not retry on every request.
RETRY_AFTER_SECONDS = 300.0
_retry_at = 0.0


def make_store() -> HotspotStore:
    return SupabaseHotspotStore()


def _snapshot(query: HotspotQuery) -> Snapshot | None:
    global _retry_at
    if (uses_synthetic_data() or query.region or query.window_days != PRECOMPUTED_WINDOW_DAYS
            or time.monotonic() < _retry_at):
        return None
    try:
        store = make_store()
        snapshot = store.read(query.country, query.time_period, query.window_days)
        if snapshot is None or datetime.now(UTC) - snapshot.computed_at > MAX_SNAPSHOT_AGE:
            return None
        # A withdrawn report must leave the map now, not at the next refresh.
        return None if store.pending_invalidations(snapshot.computed_at) else snapshot
    except Exception:  # noqa: BLE001 - any storage problem means: cluster live
        _retry_at = time.monotonic() + RETRY_AFTER_SECONDS
        logger.warning("hotspot snapshot unavailable", extra={"job_name": "hotspot_read", "outcome": "fallback"})
        return None


def _covers_country(query: HotspotQuery) -> bool:
    try:
        box = get_country(query.country).map_region.bounding_box
    except KeyError:
        return False
    return (query.south <= box.south and query.west <= box.west
            and query.north >= box.north and query.east >= box.east)


def _touches(cluster: Cluster, query: HotspotQuery) -> bool:
    margin = cluster.radius_m / 111_320.0
    return (query.south - margin <= cluster.latitude <= query.north + margin
            and query.west - margin <= cluster.longitude <= query.east + margin)


def _read_clusters(query: HotspotQuery, need_withheld: bool) -> tuple[list[Cluster], int]:
    # The stored withheld count is national, so a smaller box that needs it is clustered live.
    snapshot = None if need_withheld and not _covers_country(query) else _snapshot(query)
    if snapshot is not None:
        return [c for c in snapshot.clusters if _touches(c, query)], snapshot.suppressed_area_count
    return find_hotspots(fetch_eligible(query))


async def _clusters(query: HotspotQuery, *, need_withheld: bool = False) -> tuple[list[Cluster], int]:
    return await run_in_threadpool(_read_clusters, query, need_withheld)


async def hotspot_areas(query: HotspotQuery) -> list[HotspotArea]:
    """The HotspotSource handed to journeys for route scoring. Raises MapDataError."""
    clusters, _ = await _clusters(query)
    return [
        HotspotArea(
            id=c.id, center=Coordinates(lat=c.latitude, lng=c.longitude), radius_m=c.radius_m,
            report_count=c.report_count, intensity=c.intensity,
            weight=c.mean_confidence if c.mean_confidence is not None else 1.0,
            incident_categories=c.incident_categories, safety_concerns=c.safety_concerns,
            most_recent_report_days_ago=c.most_recent_report_days_ago,
            peak_time_period=c.peak_time_period,  # type: ignore[arg-type]
        )
        for c in clusters
    ]


async def list_hotspots(query: HotspotQuery) -> HotspotsResponse:
    clusters, suppressed = await _clusters(query, need_withheld=True)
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
