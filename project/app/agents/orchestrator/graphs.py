"""Owner C: background-only, stateless LangGraph route-advice workflow.

The live report-analysis pipeline is code-orchestrated in
app/agents/incident_analysis/job.py, not a graph.

Build per job; no checkpointer, database, network calls, or request-handler imports.
Retry paths are unrolled: the route graph permits one revision and cannot loop indefinitely.
"""

from operator import add
from typing import Annotated, Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from app.agents.base import Agent
from app.agents.integrity.agent import IntegrityAgent
from app.agents.route_risk.agent import RouteRiskAgent
from app.agents.orchestrator.rules import can_revise, valid_route_wording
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
