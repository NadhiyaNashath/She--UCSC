"""Owner A: published, aggregated hotspot areas."""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status

from app.core.countries import get_country
from app.modules.hotspots import service
from app.modules.hotspots.schemas import HotspotsResponse
from app.shared.schemas.hotspots import HotspotQuery, TimePeriodFilter

router = APIRouter(prefix="/hotspots", tags=["hotspots"])

# One call cannot scan a whole country.
MAX_BBOX_DEGREES = 2.0


def _bbox(bbox: str | None, country: str) -> tuple[float, float, float, float]:
    """``min_lng,min_lat,max_lng,max_lat``; defaults to the country's configured map box."""
    if bbox is None:
        box = get_country(country).map_region.bounding_box
        return box.west, box.south, box.east, box.north
    try:
        west, south, east, north = (float(part) for part in bbox.split(","))
    except ValueError:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "bbox must be four numbers") from None
    if not (-90 <= south < north <= 90 and -180 <= west < east <= 180):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "bbox is out of range")
    if north - south > MAX_BBOX_DEGREES or east - west > MAX_BBOX_DEGREES:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "bbox is too large")
    return west, south, east, north


@router.get("", response_model=HotspotsResponse)
async def list_hotspots(
    country: Annotated[str, Query(pattern=r"^[a-z]{2}$")] = "lk",
    region: Annotated[str | None, Query(min_length=1, max_length=64)] = None,
    bbox: Annotated[str | None, Query(max_length=100, description="min_lng,min_lat,max_lng,max_lat")] = None,
    time_period: TimePeriodFilter = "all",
    window_days: Annotated[int, Query(ge=1, le=365)] = 30,
) -> HotspotsResponse:
    try:
        west, south, east, north = _bbox(bbox, country)
    except KeyError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Country not configured") from None
    query = HotspotQuery(country=country, region=region, south=south, west=west, north=north, east=east,
                         time_period=time_period, window_days=window_days)
    try:
        return await service.list_hotspots(query)
    except service.MapDataError:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Reported areas are unavailable") from None
