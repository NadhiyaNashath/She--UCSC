"""Owner D: identity-free CaseRecord exchanged by all agent workflows."""

from pydantic import Field

from app.shared.schemas.agent_message import (
    IncidentAnalysisOutput,
    IntegrityOutput,
    RouteRiskOutput,
)
from app.shared.schemas.common import CountryRegion, Decision, StubResponse
from app.shared.schemas.trace_entry import TraceEntry


class ReportRecord(CountryRegion, StubResponse):
    """Redacted report only; reporter identity belongs in a separate unbuilt vault.

    Never add reporter IDs, NIC numbers, or identity references to reports.
    NIC verification stores only a verified flag and timestamp in that vault.
    """

    id: str = Field(min_length=1)
    redacted_text: str = "STUB: redacted report placeholder."
    consent: bool = False


class RouteToolOutput(CountryRegion, StubResponse):
    """Orchestrator-owned tool data; agents read it without changing it."""

    route_id: str
    time_minutes: float = Field(ge=0)
    distance_km: float = Field(ge=0)
    exposure_count: int = Field(ge=0)


class CaseRecord(CountryRegion, StubResponse):
    """Agent sections are separate; orchestrator owns decision and trace updates."""

    id: str = Field(min_length=1)
    report: ReportRecord | None = None
    incident_analysis: IncidentAnalysisOutput | None = None
    integrity: IntegrityOutput | None = None
    route_risk: RouteRiskOutput | None = None
    route_tools: list[RouteToolOutput] = Field(default_factory=list)
    final_route_advice: str | None = None
    evidence_quality: str = "STUB: unassessed"
    decision: Decision = "hold"
    trace: list[TraceEntry] = Field(default_factory=list)
