"""Owner C: the stored record of one report's agent handoffs (claim c3, migration 023).

Every field is a fixed code, a number or a boolean. Codes are single words of letters,
digits and underscores, so no sentence of report text, summary or identity can be stored;
migration 023 checks the same rule in the database.
"""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.shared.schemas.common import Decision

Code = Annotated[str, Field(pattern=r"^[A-Za-z0-9_]{1,64}$")]
MissingDetail = Literal["time", "location", "offender_description", "what_happened", "witnesses"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class AnalysisStep(_Strict):
    """Incident Analysis sent its result to the orchestrator (first run or revision)."""

    step: int = Field(ge=1, le=20)
    agent: Literal["incident_analysis"] = "incident_analysis"
    kind: Literal["analyse", "revise"]
    severity: Literal["unknown", "low", "medium", "high"]
    incident_type: Code | None = None
    needs_follow_up: bool
    missing: list[MissingDetail] = Field(default_factory=list, max_length=5)
    latency_ms: float = Field(ge=0, allow_inf_nan=False)


class IntegrityStep(_Strict):
    """Integrity checked the analysis (first check or re-check after a revision)."""

    step: int = Field(ge=1, le=20)
    agent: Literal["integrity"] = "integrity"
    kind: Literal["check", "recheck"]
    passed: bool
    evidence_quality: Literal["insufficient", "limited", "sufficient"] | None = None
    request_reanalysis: bool
    reasons: list[Code] = Field(default_factory=list, max_length=8)
    latency_ms: float = Field(ge=0, allow_inf_nan=False)


class ReportAgentTrace(_Strict):
    """The handoffs in order, then what the graph and the decision rules did with them."""

    steps: list[Annotated[AnalysisStep | IntegrityStep, Field(discriminator="agent")]] = Field(
        min_length=1, max_length=6)
    revisions: int = Field(ge=0, le=1)
    reanalysis_reason: Code | None = None
    urgent_revision_skipped: bool
    evidence_quality: Literal["insufficient", "limited", "sufficient"] | None = None
    decision: Decision
    escalate: bool
    priority: Literal["high", "standard"] | None = None
    case_reason: Code | None = None
    integrity_recorded: bool
