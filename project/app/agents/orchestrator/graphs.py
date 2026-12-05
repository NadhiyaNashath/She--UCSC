"""Owner C: background-only, stateless LangGraph route-advice and report workflows.

build_report_graph runs the report-analysis job (app/agents/incident_analysis/job.py)
as an agent node with Integrity's one-round handoff. It is the live report pipeline
through app/agents/orchestrator/report_pipeline.py, which reads and saves the report;
the graph itself never touches the database.

Build per job; no checkpointer, database, network calls, or request-handler imports.
Retry paths are unrolled: the route graph permits one revision and cannot loop indefinitely.
"""

from operator import add
from typing import Annotated, Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from app.agents.base import Agent
from app.agents.integrity.agent import IntegrityAgent
from app.agents.integrity.decisions import IntegrityDecision
from app.agents.integrity.node import build_report_integrity_node
from app.agents.route_risk.agent import RouteRiskAgent
from app.agents.orchestrator.rules import REANALYSIS_REASONS, can_revise, decide_report, valid_route_wording
from app.agents.orchestrator.trace import apply_message, run_agent
from app.modules.journeys.reasoning import template_advice
from app.modules.journeys.service import score_route_exposure
from app.shared.schemas.agent_message import AgentMessage
from app.shared.schemas.case_record import CaseRecord, RouteToolOutput


class WorkflowState(TypedDict, total=False):
    """Only CaseRecord is shared with agents; other fields are worker bookkeeping."""

    case: CaseRecord
    messages: Annotated[list[AgentMessage], add]
    processed_messages: int
    route_revisions: int


def _replace(case: CaseRecord, **updates: object) -> CaseRecord:
    """Validate every orchestrator-owned update, avoiding unchecked model_copy."""
    return CaseRecord.model_validate({**case.model_dump(), **updates})


def _merge_messages(state: WorkflowState) -> CaseRecord:
    case = state["case"]
    for message in state.get("messages", [])[state.get("processed_messages", 0):]:
        case = apply_message(case, message)
    return case


def build_route_graph(
    route_agent: Agent | None = None, integrity_agent: Agent | None = None,
) -> CompiledStateGraph:
    """routes/scores || corridor evidence -> draft -> audit -> revise once -> audit -> fixed fallback.

    Owner A (proposal 6.2): while the routing tool output is read, Integrity
    assesses the evidence quality of areas in the journey corridor; Route Risk
    then drafts with that uncertainty. The assessment runs only for journey
    cases (``route_context`` set); other cases keep the original sequence.
    """
    route = route_agent if route_agent is not None else RouteRiskAgent()
    integrity = integrity_agent if integrity_agent is not None else IntegrityAgent()

    def language(case: CaseRecord) -> str:
        return case.route_context.language if case.route_context else "en"

    def tools_node(state: WorkflowState) -> WorkflowState:
        case = CaseRecord.model_validate_json(state["case"].model_dump_json())
        if case.route_tools:
            # Owner A: the journeys module ran OSRM + exposure scoring before
            # enqueueing; the graph uses that tool output as-is.
            outputs = [option.model_dump() for option in case.route_tools]
        else:
            # Fixed fictional tool output for cases built without a journey request.
            score = score_route_exposure([], [])
            outputs = [RouteToolOutput(
                country=case.country, region=case.region, route_id="stub-route",
                time_minutes=12, distance_km=1, exposure_count=score.exposure_count,
            ).model_dump()]
        return {"case": _replace(case, route_tools=outputs, final_route_advice=None),
                "route_revisions": 0, "processed_messages": len(state.get("messages", []))}

    def corridor_node(state: WorkflowState) -> WorkflowState:
        # Parallel with tools_node: proposes a message only, never writes the case.
        case = state["case"]
        if case.route_context is None:
            return {"messages": []}
        return {"messages": [run_agent(integrity, case, "integrity")]}

    def evidence_node(state: WorkflowState) -> WorkflowState:
        case = _merge_messages(state)
        audit = case.integrity
        if case.route_context is not None and audit is not None and audit.evidence_quality is not None:
            # Orchestrator-owned copy: agents never write evidence_quality themselves.
            case = _replace(case, evidence_quality=audit.evidence_quality)
        return {"case": case, "processed_messages": len(state.get("messages", []))}

    def draft_node(state: WorkflowState) -> WorkflowState:
        return {"messages": [run_agent(route, state["case"], "route_risk")]}

    def audit_node(state: WorkflowState) -> WorkflowState:
        case = _merge_messages(state)
        return {"case": case, "processed_messages": len(state.get("messages", [])),
                "messages": [run_agent(integrity, case, "integrity")]}

    def collect_node(state: WorkflowState) -> WorkflowState:
        return {"case": _merge_messages(state), "processed_messages": len(state.get("messages", []))}

    def accepted(case: CaseRecord) -> bool:
        return bool(case.integrity and case.integrity.passed and case.route_risk
                    and valid_route_wording(case.route_risk.advice, language(case)))

    def audit_path(state: WorkflowState) -> Literal["finish", "revise", "template"]:
        case = state["case"]
        if accepted(case):
            return "finish"
        # No verdict on the wording, so a revision has nothing to answer.
        if case.integrity and "audit_unavailable" in case.integrity.reasons:
            return "template"
        return "revise" if can_revise(state.get("route_revisions", 0)) else "template"

    def revise_node(state: WorkflowState) -> WorkflowState:
        count = state.get("route_revisions", 0)
        if not can_revise(count):
            raise ValueError("Route revision limit reached")
        return {"messages": [run_agent(route, state["case"], "route_risk")], "route_revisions": count + 1}

    def final_path(state: WorkflowState) -> Literal["finish", "template"]:
        return "finish" if accepted(state["case"]) else "template"

    def finish_node(state: WorkflowState) -> WorkflowState:
        case = state["case"]
        if case.route_risk is None or not accepted(case):
            raise ValueError("Route draft must pass audit and wording rules")
        return {"case": _replace(case, final_route_advice=case.route_risk.advice)}

    def template_node(state: WorkflowState) -> WorkflowState:
        # Owner A: the fixed template is built directly from tool output, in
        # the viewer's language (shared locale files).
        case = state["case"]
        advice = template_advice([option.model_dump() for option in case.route_tools], language(case))
        if not valid_route_wording(advice, language(case)):
            raise ValueError("Fallback violates route wording rules")
        return {"case": _replace(case, final_route_advice=advice)}

    graph = StateGraph(WorkflowState)
    for name, node in (("routes_scores", tools_node), ("corridor_evidence", corridor_node),
                       ("evidence", evidence_node), ("draft", draft_node), ("audit", audit_node),
                       ("collect", collect_node), ("revise", revise_node), ("reaudit", audit_node),
                       ("recollect", collect_node), ("finish", finish_node), ("template", template_node)):
        graph.add_node(name, node)
    graph.add_edge(START, "routes_scores")
    graph.add_edge(START, "corridor_evidence")
    graph.add_edge(["routes_scores", "corridor_evidence"], "evidence")
    graph.add_edge("evidence", "draft")
    graph.add_edge("draft", "audit")
    graph.add_edge("audit", "collect")
    graph.add_conditional_edges("collect", audit_path)
    graph.add_edge("revise", "reaudit")
    graph.add_edge("reaudit", "recollect")
    graph.add_conditional_edges("recollect", final_path)
    graph.add_edge("finish", END)
    graph.add_edge("template", END)
    return graph.compile()


class ReportWorkflowState(TypedDict, total=False):
    """Only CaseRecord is shared with agents; other fields are worker bookkeeping."""

    case: CaseRecord
    messages: Annotated[list[AgentMessage], add]
    processed_messages: int
    analysis_revisions: int
    reanalysis_reason: str
    # Read by the Integrity node: the retry count, and its checks reused on re-audit.
    completed_retries: int
    report_integrity_decision: IntegrityDecision
    report_integrity_snapshot: str
    # Set when Integrity asked for a revision that was skipped because the report is urgent.
    urgent_revision_skipped: bool


class _Revision(Agent):
    """Lets run_agent validate a revision exactly like a first run."""

    name = "incident_analysis"

    def __init__(self, analysis: Agent, reason: str):
        self._analysis, self._reason = analysis, reason

    def run(self, case_record: CaseRecord) -> AgentMessage:
        return self._analysis.revise(case_record, self._reason)


def build_report_graph(analysis_agent: Agent, integrity_agent: IntegrityAgent | None = None) -> CompiledStateGraph:
    """analyse -> Integrity check -> re-analyse once on a revisable reason -> check again -> decide.

    The analysis agent must provide revise(case, reason). The graph owns the cap
    (can_revise) and the choice of reason; Integrity only reports disagreement.
    An agent that offers escalates_urgently(case_id) is never sent back for a
    report it has already sent to an officer at high priority: the re-run could
    not lower that result and would only delay the officer case.
    """
    if not callable(getattr(analysis_agent, "revise", None)):
        raise ValueError("The analysis agent must accept Integrity feedback through revise()")
    integrity_node = build_report_integrity_node(integrity_agent)

    def analyse_node(state: ReportWorkflowState) -> ReportWorkflowState:
        return {"messages": [run_agent(analysis_agent, state["case"], "incident_analysis")]}

    def check_node(state: ReportWorkflowState) -> ReportWorkflowState:
        case = _merge_messages(state)
        update = integrity_node({**state, "case": case})
        return {**update, "case": case, "processed_messages": len(state.get("messages", []))}

    def collect_node(state: ReportWorkflowState) -> ReportWorkflowState:
        return {"case": _merge_messages(state), "processed_messages": len(state.get("messages", []))}

    def reason_for(case: CaseRecord) -> str | None:
        integrity = case.integrity
        if integrity is None or integrity.passed or not integrity.request_reanalysis:
            return None
        return next((reason for reason in integrity.reasons if reason in REANALYSIS_REASONS), None)

    urgent = getattr(analysis_agent, "escalates_urgently", None)

    def skipped_as_urgent(state: ReportWorkflowState) -> bool:
        return callable(urgent) and bool(urgent(state["case"].id))

    def check_path(state: ReportWorkflowState) -> Literal["revise", "finish"]:
        reason = reason_for(state["case"])
        if reason is None or not can_revise(state.get("analysis_revisions", 0)) or skipped_as_urgent(state):
            return "finish"
        return "revise"

    def revise_node(state: ReportWorkflowState) -> ReportWorkflowState:
        count = state.get("analysis_revisions", 0)
        reason = reason_for(state["case"])
        if reason is None or not can_revise(count):
            raise ValueError("Analysis revision not allowed")
        message = run_agent(_Revision(analysis_agent, reason), state["case"], "incident_analysis")
        return {"messages": [message], "analysis_revisions": count + 1,
                "completed_retries": count + 1, "reanalysis_reason": reason}

    def finish_node(state: ReportWorkflowState) -> ReportWorkflowState:
        """Copy Integrity's evidence quality into the case and apply the fixed decision rule.

        The decision is recorded, not acted on: the officer case comes from the analysis
        job's own escalation rule, unchanged. decide_report accepts only sufficient or
        insufficient, so Integrity's "limited" counts as insufficient there.
        """
        case = state["case"]
        analysis, integrity = case.incident_analysis, case.integrity
        quality = integrity.evidence_quality if integrity and integrity.evidence_quality else "insufficient"
        decision = decide_report(
            severity=analysis.severity if analysis else "unknown",
            evidence_quality="sufficient" if quality == "sufficient" else "insufficient",
            integrity_passed=bool(integrity and integrity.passed),
            needs_follow_up=bool(analysis and analysis.needs_follow_up),
        )
        skipped = (state.get("analysis_revisions", 0) == 0 and reason_for(case) is not None
                   and skipped_as_urgent(state))
        return {"case": _replace(case, evidence_quality=quality, decision=decision),
                "urgent_revision_skipped": skipped}

    graph = StateGraph(ReportWorkflowState)
    for name, node in (("analyse", analyse_node), ("check", check_node), ("collect", collect_node),
                       ("revise", revise_node), ("recheck", check_node), ("recollect", collect_node),
                       ("finish", finish_node)):
        graph.add_node(name, node)
    graph.add_edge(START, "analyse")
    graph.add_edge("analyse", "check")
    graph.add_edge("check", "collect")
    graph.add_conditional_edges("collect", check_path)
    # Unrolled: after one revision the graph always finishes, whatever Integrity says.
    graph.add_edge("revise", "recheck")
    graph.add_edge("recheck", "recollect")
    graph.add_edge("recollect", "finish")
    graph.add_edge("finish", END)
    return graph.compile()
