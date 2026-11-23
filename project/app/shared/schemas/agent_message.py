"""Owner D: typed agent-owned outputs and the shared message envelope."""

from typing import Literal

from pydantic import Field, model_validator

from app.shared.schemas.common import AgentName, CountryRegion, StubResponse


class IncidentAnalysisOutput(StubResponse):
    """Only Incident Analysis may supply this section."""

    severity: Literal["unknown", "low", "medium", "high"] = "unknown"
    summary: str = "STUB: incident analysis pending."
    needs_follow_up: bool = False


class IntegrityOutput(StubResponse):
    """Only Integrity may supply this section."""

    passed: bool = False
    request_reanalysis: bool = False
    reason: str = "STUB: integrity checks pending."


class RouteRiskOutput(StubResponse):
    """Only Route Risk may supply this section."""

    advice: str = "STUB: lowest reported exposure; not enough data."


AgentOutput = IncidentAnalysisOutput | IntegrityOutput | RouteRiskOutput


class AgentMessage(CountryRegion, StubResponse):
    """An agent proposes its own section; the orchestrator validates and applies it."""

    case_id: str = Field(min_length=1)
    sender: AgentName
    receiver: Literal["orchestrator"] = "orchestrator"
    content: AgentOutput
    latency_ms: float = Field(default=0, ge=0, allow_inf_nan=False)

    @model_validator(mode="after")
    def validate_section_owner(self) -> "AgentMessage":
        """Reject messages proposing output for another agent's section."""
        expected: dict[str, type[StubResponse]] = {
            "incident_analysis": IncidentAnalysisOutput,
            "integrity": IntegrityOutput,
            "route_risk": RouteRiskOutput,
        }
        if not isinstance(self.content, expected[self.sender]):
            raise ValueError("Agent output must match its sender's owned section")
        return self
