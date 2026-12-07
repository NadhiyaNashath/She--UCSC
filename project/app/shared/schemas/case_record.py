"""Owner D: identity-free CaseRecord exchanged by all agent workflows."""

from typing import Literal

from pydantic import Field, model_validator

from app.shared.schemas.agent_message import (
    IncidentAnalysisOutput,
    IntegrityOutput,
    RouteRiskOutput,
)
from app.shared.schemas.common import CountryRegion, Decision, SharedModel, StubResponse
from app.shared.schemas.trace_entry import TraceEntry


class ReportRecord(CountryRegion, StubResponse):
    """Redacted report only; reporter identity belongs in a separate unbuilt vault.

    Never add reporter IDs, NIC numbers, or identity references to reports.
    NIC verification stores only a verified flag and timestamp in that vault.
    """

    id: str = Field(min_length=1)
    redacted_text: str = "STUB: redacted report placeholder."
    consent: bool = False


class RouteAreaFact(SharedModel):
    """One reported area along a route, as aggregates. No id, place or report."""

    area: str = Field(max_length=16)
    report_count: int = Field(ge=0)
    incident_categories: list[str] = Field(default_factory=list, max_length=3)
    safety_concerns: list[str] = Field(default_factory=list, max_length=3)
    usual_time: str | None = Field(default=None, max_length=16)
    newest_report_days_ago: int | None = Field(default=None, ge=0)
    km_inside: float = Field(default=0, ge=0)


class HelpPointFact(SharedModel):
    """Owner A: a place to ask for help near a route. A name and distances; no coordinates."""

    kind: Literal["police"] = "police"
    name: str | None = Field(default=None, max_length=80)
    metres_from_route: int = Field(ge=0)
    km_from_start: float = Field(ge=0)


class RouteToolOutput(CountryRegion, StubResponse):
    """Orchestrator-owned tool data; agents read it without changing it."""

    route_id: str
    time_minutes: float = Field(ge=0)
    distance_km: float = Field(ge=0)
    exposure_count: int = Field(ge=0)
    # Owner A: the route scorer's decision, which advice must follow. At most
    # one route is suggested; none is when no detour is worth recommending.
    suggested: bool = False
    lowest_exposure: bool = False
    # One of the routes Route Risk may recommend: the fewest reported areas.
    allowed: bool = False
    # Shown for the traveller to weigh, though it takes more than the extra time chosen.
    beyond_extra_time: bool = False
    # What Route Risk weighs against the time: aggregates only.
    extra_minutes: float = Field(default=0, ge=0)
    area_distance_km: float = Field(default=0, ge=0)
    # How much less of it than the fastest route; negative when more.
    area_km_less_than_fastest: float = 0
    reports_passed: int = Field(default=0, ge=0)
    newest_report_days_ago: int | None = Field(default=None, ge=0)
    report_peak_times: list[str] = Field(default_factory=list, max_length=8)
    incident_categories: list[str] = Field(default_factory=list, max_length=3)
    safety_concerns: list[str] = Field(default_factory=list, max_length=3)
    # What the agent's inspect and compare tools read.
    areas: list[RouteAreaFact] = Field(default_factory=list, max_length=60)
    # Owner A: police stations within reach of the route, from OpenStreetMap.
    # The count covers all of them; the list holds the first few passed.
    police_nearby: int = Field(default=0, ge=0)
    help_points: list[HelpPointFact] = Field(default_factory=list, max_length=8)


class RouteContext(CountryRegion, StubResponse):
    """Owner A: orchestrator-owned journey request context for the route graph.

    What the traveller asked for, without who or where they are: no
    coordinates, no identity. Route Risk weighs time against exposure with it.
    """

    mode: Literal["walk", "drive"]
    time_period: str = Field(default="all", max_length=16)
    # The extra time the traveller chose to accept; the rules enforce it.
    extra_time: Literal["default", "more", "any"] = "default"
    # The viewer's language: advice is drafted and audited in it.
    language: str = Field(default="en", pattern=r"^[a-z]{2}$")
    # An area around the start or destination is crossed by every route.
    unavoidable_areas: int = Field(default=0, ge=0)

    @model_validator(mode="before")
    @classmethod
    def _ignore_stored_extra_time(cls, data: object) -> object:
        """Advice rows saved with the earlier minute limit can still be read."""
        if isinstance(data, dict):
            return {key: value for key, value in data.items() if key != "max_extra_minutes"}
        return data


class CorridorArea(CountryRegion, StubResponse):
    """Owner A: area report-count lookup for areas near the journey (tool output).

    Aggregates only: an area id, how many reports formed it and how much it
    should move a decision. Integrity assesses evidence quality from these.
    """

    area_id: str = Field(min_length=1, max_length=64)
    report_count: int = Field(ge=0)
    weight: float = Field(default=1.0, ge=0, le=1)
    avoidable: bool = True


class CaseRecord(CountryRegion, StubResponse):
    """Agent sections are separate; orchestrator owns decision and trace updates."""

    id: str = Field(min_length=1)
    report: ReportRecord | None = None
    incident_analysis: IncidentAnalysisOutput | None = None
    integrity: IntegrityOutput | None = None
    route_risk: RouteRiskOutput | None = None
    route_tools: list[RouteToolOutput] = Field(default_factory=list)
    # Owner A: set for journey cases only; report cases leave both empty.
    route_context: RouteContext | None = None
    route_corridor: list[CorridorArea] = Field(default_factory=list)
    final_route_advice: str | None = None
    evidence_quality: str = "STUB: unassessed"
    decision: Decision = "hold"
    trace: list[TraceEntry] = Field(default_factory=list)
