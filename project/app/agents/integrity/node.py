"""Report-graph adapter for existing Integrity tools; no persistence or model calls."""

from operator import add
from hashlib import sha256
from typing import Annotated, TypedDict

from app.agents.base import Agent
from app.agents.integrity.agent import IntegrityAgent
from app.agents.integrity.decisions import IntegrityDecision
from app.agents.orchestrator.trace import run_agent
from app.shared.schemas.agent_message import AgentMessage, IntegrityOutput
from app.shared.schemas.case_record import CaseRecord


class ReportIntegrityState(TypedDict, total=False):
    case: CaseRecord
    messages: Annotated[list[AgentMessage], add]
    completed_retries: int
    report_integrity_decision: IntegrityDecision
    report_integrity_snapshot: str


def report_snapshot(case: CaseRecord) -> str:
    """Bind reusable findings to this redacted report and jurisdiction."""
    return sha256(case.model_dump_json(include={"id", "country", "region", "report"}).encode()).hexdigest()


def _assess(case: CaseRecord, completed_retries: int, agent: IntegrityAgent, *,
            cached_decision: IntegrityDecision | None = None, compare_analysis: bool = True):
    # Match the graph's message boundary: tools receive an isolated snapshot.
    if type(completed_retries) is not int or completed_retries < 0:
        raise ValueError("Retry count must be a non-negative integer")
    isolated = CaseRecord.model_validate_json(case.model_dump_json())
    before = isolated.model_dump_json()
    try:
        decision = (agent.assess_report(isolated, completed_retries=completed_retries)
                    if cached_decision is None else cached_decision)
        decision = IntegrityDecision.model_validate(decision.model_dump(warnings=False))
        if isolated.model_dump_json() != before:
            raise ValueError("integrity_mutated_case")
    except Exception:
        decision = IntegrityDecision(action="processing_error", reasons=("ASSESSMENT_UNAVAILABLE",))

    reasons = list(decision.reasons)
    analysis = case.incident_analysis
    assessable = case.report is not None and not case.route_tools and case.route_risk is None
    mismatch = False
    if compare_analysis and assessable and decision.action != "not_assessed":
        if analysis is None or not analysis.summary.strip() or analysis.summary.lstrip().startswith("STUB:"):
            reasons.append("ANALYSIS_REQUIRED_FIELDS_EMPTY")
            mismatch = True
        if analysis is not None and decision.missing_fields:
            if analysis.severity == "high":
                reasons.append("HIGH_SEVERITY_WITH_MISSING_INFORMATION")
                mismatch = True
            elif not analysis.needs_follow_up:
                reasons.append("ANALYSIS_OMITTED_MISSING_INFORMATION")
                mismatch = True

    # This is completeness of the available checks, never truth or publication clearance.
    if decision.action in ("processing_error", "not_assessed", "redact_and_recheck") or decision.missing_fields:
        quality = "insufficient"
    elif decision.action != "continue_processing" or decision.unassessed_fields or decision.flags:
        quality = "limited"
    elif "HISTORY_TRUNCATED" in decision.limitations or "BURST_HISTORY_INCOMPLETE" in decision.limitations:
        quality = "limited"
    else:
        quality = "sufficient"
    passed = decision.action == "continue_processing" and quality == "sufficient" and not mismatch
    # This reports the disagreement. The graph owns can_revise() and routing.
    request_reanalysis = mismatch
    if decision.flags:
        reasons.append("CHECK_FLAGS_PRESENT")
    reasons = list(dict.fromkeys(reasons))[:8]
    primary_reason = next((reason for reason in reasons if reason.startswith((
        "ANALYSIS_", "HIGH_SEVERITY_"))), reasons[0])
    output = IntegrityOutput(passed=passed, evidence_quality=quality,
        request_reanalysis=request_reanalysis, reason=primary_reason, reasons=reasons)
    message = AgentMessage(case_id=case.id, country=case.country, region=case.region,
        sender="integrity", content=output)
    return message, decision


def assess_report_message(
    case: CaseRecord, *, completed_retries: int = 0, agent: IntegrityAgent | None = None,
) -> AgentMessage:
    """Return the shared envelope for one assessment; never rerun analysis here."""
    adapter = _ReportIntegrityAdapter(agent if agent is not None else IntegrityAgent(), completed_retries)
    return run_agent(adapter, case, "integrity")


class _ReportIntegrityAdapter(Agent):
    name = "integrity"

    def __init__(self, assessor, completed_retries, cached_decision=None, compare_analysis=True):
        self.assessor = assessor
        self.completed_retries = completed_retries
        self.cached_decision = cached_decision
        self.compare_analysis = compare_analysis
        self.decision = None

    def run(self, case_record: CaseRecord) -> AgentMessage:
        message, self.decision = _assess(case_record, self.completed_retries, self.assessor,
            cached_decision=self.cached_decision, compare_analysis=self.compare_analysis)
        return message


def build_report_integrity_node(agent: IntegrityAgent | None = None, *, compare_analysis: bool = True):
    """Add the returned callable with graph.add_node('integrity', node).

    Uses run_agent for validation and timing. The orchestrator applies/traces
    messages and owns the retry limit; missing facts must remain missing.
    """
    assessor = agent if agent is not None else IntegrityAgent()

    def integrity_node(state: ReportIntegrityState) -> ReportIntegrityState:
        snapshot = report_snapshot(state["case"])
        cached = state.get("report_integrity_decision")
        if cached is not None and state.get("report_integrity_snapshot") != snapshot:
            raise ValueError("integrity_findings_report_mismatch")
        adapter = _ReportIntegrityAdapter(assessor, state.get("completed_retries", 0), cached, compare_analysis)
        message = run_agent(adapter, state["case"], "integrity")
        return {"messages": [message], "report_integrity_decision": adapter.decision,
                "report_integrity_snapshot": snapshot}

    return integrity_node
