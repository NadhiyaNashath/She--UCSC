"""Owner A: aggregate hotspot contracts; no individual reports are returned."""

from pydantic import Field

from app.shared.schemas.common import CountryRegion, StubResponse


class HotspotCell(CountryRegion, StubResponse):
    """Grid aggregate; under-three-report cells cannot validate."""

    cell_id: str = "stub-grid-cell"
    report_count: int = Field(default=3, ge=3)
    grid_size_km: float = 1.0


class HotspotsResponse(StubResponse):
    cells: list[HotspotCell]
    message: str = "STUB: fictional grid aggregate; no DBSCAN or database query performed."
