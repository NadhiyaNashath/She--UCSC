"""Owner A: aggregate hotspot contracts. No individual report is ever returned."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import Field

from app.shared.schemas.common import Coordinates, CountryRegion, SharedModel
from app.shared.schemas.hotspots import (
    MIN_HOTSPOT_RADIUS_M,
    MIN_REPORTS_PER_HOTSPOT,
    EvidenceLevel,
    TimePeriod,
)


class HotspotCell(CountryRegion):
    """Tool output of cluster_hotspots: one area with at least three reports."""

    cell_id: str = Field(min_length=1)
    center: Coordinates
    report_count: int = Field(ge=MIN_REPORTS_PER_HOTSPOT)
    radius_m: float = Field(ge=MIN_HOTSPOT_RADIUS_M)
    grid_size_km: float = 1.0


class Hotspot(SharedModel):
    """An aggregated area, not an incident."""

    id: str
    center: Coordinates
    # District/city label, or null when the geocoder could not be reached.
    area_name: str | None = None
    radius_m: Annotated[float, Field(ge=MIN_HOTSPOT_RADIUS_M)]
    report_count: Annotated[int, Field(ge=MIN_REPORTS_PER_HOTSPOT)]
    intensity: Annotated[float, Field(ge=0, le=1)]
    top_incident_categories: Annotated[list[str], Field(max_length=3)]
    top_safety_concerns: Annotated[list[str], Field(max_length=3)]
    peak_time_period: TimePeriod | None
    most_recent_report_days_ago: Annotated[int, Field(ge=0)]
    # Null until Incident Analysis stores a confidence for these reports.
    mean_confidence: Annotated[float, Field(ge=0, le=1)] | None
    evidence_level: EvidenceLevel


class HotspotsResponse(SharedModel):
    generated_at: datetime
    country: str
    window_days: Annotated[int, Field(gt=0)]
    min_reports_per_hotspot: Annotated[int, Field(ge=MIN_REPORTS_PER_HOTSPOT)]
    grid_version: Literal["spherical-bands-v1"] = "spherical-bands-v1"
    hotspots: list[Hotspot]
    # Places held back for having too few reports, so the map can say so
    # rather than show blank space that reads as safety.
    suppressed_area_count: Annotated[int, Field(ge=0)]
    evidence_level: EvidenceLevel
    # Keep the status honest: fictional fixture data is labelled as such.
    data_source: Literal["database", "synthetic"]
