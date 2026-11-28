"""Owner A (shared contract): aggregated hotspot areas passed from hotspots to journeys.

Modules may not import each other's internals, so the hotspots module publishes
areas in this shape and the journeys module scores routes against it. Only
aggregates cross this boundary: no report, report id, grid membership or
individual coordinate is ever part of a HotspotArea.

Additive file. Changes to it need agreement from all four owners.
"""

from collections.abc import Awaitable, Callable
from typing import Annotated, Literal

from pydantic import Field

from app.shared.schemas.common import Coordinates, SharedModel

# Same vocabulary as reports.time_period, so a filter and a stored value never
# need translating between modules.
TimePeriod = Literal["morning", "afternoon", "evening", "night", "late_night", "unknown"]
TimePeriodFilter = Literal["all", "morning", "afternoon", "evening", "night", "late_night", "unknown"]

# How well the reports behind an answer support it. No reports is
# "insufficient", never an implication of safety.
EvidenceLevel = Literal["insufficient", "limited", "moderate"]

# Rule 1 (ARCHITECTURE section 8): areas below this are never published.
MIN_REPORTS_PER_HOTSPOT: int = 3

# Report locations arrive coarsened to the ~1 km spherical-bands-v1 grid, so a
# published area can never be tighter than half a cell around its centre.
MIN_HOTSPOT_RADIUS_M: float = 500.0


class HotspotArea(SharedModel):
    """One publishable area. Carries aggregates only, never report content."""

    id: str = Field(min_length=1, max_length=64)
    center: Coordinates
    radius_m: Annotated[float, Field(ge=MIN_HOTSPOT_RADIUS_M, le=20_000)]
    report_count: Annotated[int, Field(ge=MIN_REPORTS_PER_HOTSPOT)]
    # Recency/severity/confidence weighted size, relative to the busiest area.
    intensity: Annotated[float, Field(ge=0, le=1)]
    # How much the area should move a route decision. 1.0 until AI confidence
    # exists for the reports behind it; lower when the analysis was unsure.
    weight: Annotated[float, Field(ge=0, le=1)] = 1.0
    incident_categories: Annotated[list[str], Field(max_length=3)] = Field(default_factory=list)
    safety_concerns: Annotated[list[str], Field(max_length=3)] = Field(default_factory=list)
    # How fresh the reports are and when they mostly happened, for route advice.
    most_recent_report_days_ago: Annotated[int, Field(ge=0)] | None = None
    peak_time_period: TimePeriod | None = None


class HotspotQuery(SharedModel):
    """Which areas to read. The box is bounded by the caller."""

    country: str = Field(pattern=r"^[a-z]{2}$")
    region: str | None = Field(default=None, min_length=1, max_length=64)
    south: float = Field(ge=-90, le=90)
    west: float = Field(ge=-180, le=180)
    north: float = Field(ge=-90, le=90)
    east: float = Field(ge=-180, le=180)
    time_period: TimePeriodFilter = "all"
    window_days: int = Field(default=30, ge=1, le=365)


# Implemented by the hotspots module and injected into journeys at app start.
HotspotSource = Callable[[HotspotQuery], Awaitable[list[HotspotArea]]]
