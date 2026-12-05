"""Owner D: typed agent-owned outputs and the shared message envelope."""

from typing import Literal

from pydantic import Field, model_validator

from app.shared.schemas.common import AgentName, CountryRegion, StubResponse


class IncidentAnalysisOutput(StubResponse):
    """Only Incident Analysis may supply this section."""

    severity: Literal["unknown", "low", "medium", "high"] = "unknown"
    summary: str = "STUB: incident analysis pending."
    needs_follow_up: bool = False
    # What the report does not establish, from the analysis schema's fixed values.
    missing_details: list[Literal[
        "time", "location", "offender_description", "what_happened", "witnesses",
    ]] = Field(default_factory=list, max_length=5)
    incident_type: str | None = Field(default=None, max_length=32)


class IntegrityOutput(StubResponse):
    """Only Integrity may supply this section."""

    passed: bool = False
    request_reanalysis: bool = False
    reason: str = "STUB: integrity checks pending."
    # Owner A, route cases: the structured Agent 2 -> Agent 3 message
    # (proposal 5.2), e.g. {"verdict": "reject", "reasons": ["unsafe_claim"],
    # "required": "use 'lowest reported exposure'"}. "assessed" is the corridor
    # evidence assessment that runs before any draft exists.
    verdict: Literal["pass", "reject", "assessed"] | None = None
    reasons: list[str] = Field(default_factory=list, max_length=8)
    required: str | None = Field(default=None, max_length=300)
    evidence_quality: Literal["insufficient", "limited", "sufficient"] | None = None


class RouteRiskOutput(StubResponse):
    """Only Route Risk may supply this section."""

    advice: str = "STUB: lowest reported exposure; not enough data."
    # Owner A: the route Route Risk recommends, and whether a model chose it
    # (otherwise the rules did). Integrity audits both with the advice.
    recommended_route_id: str | None = Field(default=None, max_length=64)
    by_model: bool = False
    # Owner A: why an enabled model's draft was not used: the call failed, or
    # its reply could not be used.
    model_failure: Literal["unavailable", "unusable"] | None = None
    # The tools Route Risk chose to call, in order ("inspect_route:route-2").
    tool_calls: list[str] = Field(default_factory=list, max_length=8)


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
