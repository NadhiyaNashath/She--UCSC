"""Owner A: geographic aggregate hotspot stub endpoint."""

from typing import Annotated

from fastapi import APIRouter, Query

from app.modules.hotspots import service
from app.modules.hotspots.schemas import HotspotsResponse

router = APIRouter(prefix="/hotspots", tags=["hotspots"])


@router.get("", response_model=HotspotsResponse)
def list_hotspots(
    country: Annotated[str, Query(pattern=r"^[a-z]{2}$")] = "lk",
    region: Annotated[str, Query(min_length=1)] = "stub-region",
) -> HotspotsResponse:
    return service.list_hotspots(country, region)
