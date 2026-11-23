"""Owner A: fixed hotspot cells; real DBSCAN background job is pending."""

from app.modules.hotspots.schemas import HotspotCell, HotspotsResponse
from app.shared.schemas.common import Coordinates

MIN_REPORTS: int = 3


def cluster_hotspots(
    points: list[Coordinates], min_reports: int = MIN_REPORTS,
    *, country: str = "lk", region: str = "stub-region",
) -> list[HotspotCell]:
    """STUB: gate a fictional aggregate; no spatial grouping or DBSCAN runs.

    All supplied points are treated as fictional inputs to one placeholder cell.
    A threshold below three is forbidden even when the caller requests it.
    """
    if isinstance(min_reports, bool) or not isinstance(min_reports, int) or min_reports < MIN_REPORTS:
        raise ValueError("Hotspots require at least three reports")
    if len(points) < min_reports:
        return []
    return [HotspotCell(country=country, region=region, report_count=len(points))]


def list_hotspots(country: str, region: str) -> HotspotsResponse:
    return HotspotsResponse(cells=[HotspotCell(country=country, region=region)])
