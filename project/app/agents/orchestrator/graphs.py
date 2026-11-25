"""Owner C: background-only, stateless LangGraph report and route stub workflows.

Build per job; no checkpointer, database, network calls, or request-handler imports.
Retry paths are unrolled: each permits one revision and cannot loop indefinitely.
"""

from operator import add
from typing import Annotated, Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from app.agents.base import Agent
from app.agents.incident_analysis.agent import IncidentAnalysisAgent
from app.agents.integrity.agent import IntegrityAgent
from app.agents.route_risk.agent import RouteRiskAgent
from app.agents.orchestrator.rules import can_revise, decide_report, valid_route_wording
from app.agents.orchestrator.trace import apply_message, run_agent
from app.modules.journeys.schemas import RoutesRequest
from app.modules.journeys.service import routes, score_route_exposure
from app.modules.reports.service import redact
from app.shared.schemas.agent_message import AgentMessage
from app.shared.schemas.case_record import CaseRecord, RouteToolOutput


class WorkflowState(TypedDict, total=False):
    """Only CaseRecord is shared with agents; other fields are worker bookkeeping."""

    case: CaseRecord
    messages: Annotated[list[AgentMessage], add]
    processed_messages: int
    report_revisions: int
    route_revisions: int


def _replace(case: CaseRecord, **updates: object) -> CaseRecord:
    """Validate every orchestrator-owned update, avoiding unchecked model_copy."""
    return CaseRecord.model_validate({**case.model_dump(), **updates})


def _merge_messages(state: WorkflowState) -> CaseRecord:
    case = state["case"]
    for message in state.get("messages", [])[state.get("processed_messages", 0):]:
        case = apply_message(case, message)
    return case


def build_report_graph(
    incident_agent: Agent | None = None, integrity_agent: Agent | None = None,
) -> CompiledStateGraph:
    """redact -> parallel analysis/audit -> assessment -> optional one revision -> rules."""
    incident = incident_agent if incident_agent is not None else IncidentAnalysisAgent()
    integrity = integrity_agent if integrity_agent is not None else IntegrityAgent()

    def redact_node(state: WorkflowState) -> WorkflowState:
        case = CaseRecord.model_validate_json(state["case"].model_dump_json())
        if case.report is not None:
            if (case.report.country, case.report.region) != (case.country, case.region):
                raise ValueError("Report geographic scope mismatch")
            # Regex identifiers only; this does not clear names/addresses for a
            # real provider. Full report/provider enablement remains gated.
            report = {**case.report.model_dump(), "redacted_text": redact(case.report.redacted_text).text}
            case = _replace(case, report=report)
        return {"case": case, "report_revisions": 0, "processed_messages": len(state.get("messages", []))}

    def analysis_node(state: WorkflowState) -> WorkflowState:
        return {"messages": [run_agent(incident, state["case"], "incident_analysis")]}

    def integrity_node(state: WorkflowState) -> WorkflowState:
        return {"messages": [run_agent(integrity, state["case"], "integrity")]}

    def assessment_node(state: WorkflowState) -> WorkflowState:
        case = _merge_messages(state)
        # Deliberately no real evidence-quality inference in this phase.
        return {"case": _replace(case, evidence_quality="STUB: insufficient"),
                "processed_messages": len(state.get("messages", []))}

    def review_path(state: WorkflowState) -> Literal["revise", "decide"]:
        audit = state["case"].integrity
        return "revise" if audit and audit.request_reanalysis and can_revise(state.get("report_revisions", 0)) else "decide"

    def revise_node(state: WorkflowState) -> WorkflowState:
        count = state.get("report_revisions", 0)
        if not can_revise(count):
            raise ValueError("Report revision limit reached")
        return {"messages": [run_agent(incident, state["case"], "incident_analysis")], "report_revisions": count + 1}

    def reaudit_node(state: WorkflowState) -> WorkflowState:
        case = _merge_messages(state)
        return {"case": case, "processed_messages": len(state.get("messages", [])),
                "messages": [run_agent(integrity, case, "integrity")]}

    def decision_node(state: WorkflowState) -> WorkflowState:
        case = state["case"]
        analysis, audit = case.incident_analysis, case.integrity
        decision = decide_report(
            severity=analysis.severity if analysis else "unknown", evidence_quality="insufficient",
            integrity_passed=audit.passed if audit else False,
            needs_follow_up=analysis.needs_follow_up if analysis else False,
        )
        return {"case": _replace(case, decision=decision)}

    graph = StateGraph(WorkflowState)
    for name, node in (("redact", redact_node), ("incident_analysis", analysis_node),
                       ("integrity", integrity_node), ("assessment", assessment_node),
                       ("revise", revise_node), ("reaudit", reaudit_node),
                       ("reassessment", assessment_node), ("decide", decision_node)):
        graph.add_node(name, node)
    graph.add_edge(START, "redact")
    graph.add_edge("redact", "incident_analysis")
    graph.add_edge("redact", "integrity")
    graph.add_edge(["incident_analysis", "integrity"], "assessment")
    graph.add_conditional_edges("assessment", review_path)
    graph.add_edge("revise", "reaudit")
    graph.add_edge("reaudit", "reassessment")
    graph.add_edge("reassessment", "decide")
    graph.add_edge("decide", END)
    return graph.compile()


def build_route_graph(
    route_agent: Agent | None = None, integrity_agent: Agent | None = None,
) -> CompiledStateGraph:
    """routes/scores -> draft -> audit -> revise once -> audit -> fixed fallback."""
    route = route_agent if route_agent is not None else RouteRiskAgent()
    integrity = integrity_agent if integrity_agent is not None else IntegrityAgent()

    def tools_node(state: WorkflowState) -> WorkflowState:
        case = CaseRecord.model_validate_json(state["case"].model_dump_json())
        # Fixed fictional tool inputs; real route geometry is not built yet.
        point = {"lat": 7.87, "lng": 80.77}
        options = routes(RoutesRequest.model_validate({
            "from": point, "to": point, "mode": "walk", "country": case.country, "region": case.region,
        }))
        score = score_route_exposure([], [])
        outputs = [RouteToolOutput(
            country=case.country, region=case.region, route_id=option.id,
            time_minutes=option.time_minutes, distance_km=option.distance_km,
            exposure_count=score.exposure_count,
        ).model_dump() for option in options.routes]
        return {"case": _replace(case, route_tools=outputs, final_route_advice=None),
                "route_revisions": 0, "processed_messages": len(state.get("messages", []))}

    def draft_node(state: WorkflowState) -> WorkflowState:
        return {"messages": [run_agent(route, state["case"], "route_risk")]}

    def audit_node(state: WorkflowState) -> WorkflowState:
        case = _merge_messages(state)
        return {"case": case, "processed_messages": len(state.get("messages", [])),
                "messages": [run_agent(integrity, case, "integrity")]}

    def collect_node(state: WorkflowState) -> WorkflowState:
        return {"case": _merge_messages(state), "processed_messages": len(state.get("messages", []))}

    def accepted(case: CaseRecord) -> bool:
        return bool(case.integrity and case.integrity.passed and case.route_risk and valid_route_wording(case.route_risk.advice))

    def audit_path(state: WorkflowState) -> Literal["finish", "revise", "template"]:
        if accepted(state["case"]):
            return "finish"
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
        case = state["case"]
        if case.route_tools:
            best = min(case.route_tools, key=lambda option: option.exposure_count)
            advice = (f"STUB: Route {best.route_id} has the lowest reported exposure "
                      f"among fictional options ({best.exposure_count} reports). Not enough data to assess actual conditions.")
        else:
            advice = "STUB: lowest reported exposure unavailable; not enough data."
        if not valid_route_wording(advice):
            raise ValueError("Fallback violates route wording rules")
        return {"case": _replace(case, final_route_advice=advice)}

    graph = StateGraph(WorkflowState)
    for name, node in (("routes_scores", tools_node), ("draft", draft_node), ("audit", audit_node),
                       ("collect", collect_node), ("revise", revise_node), ("reaudit", audit_node),
                       ("recollect", collect_node), ("finish", finish_node), ("template", template_node)):
        graph.add_node(name, node)
    graph.add_edge(START, "routes_scores")
    graph.add_edge("routes_scores", "draft")
    graph.add_edge("draft", "audit")
    graph.add_edge("audit", "collect")
    graph.add_conditional_edges("collect", audit_path)
    graph.add_edge("revise", "reaudit")
    graph.add_edge("reaudit", "recollect")
    graph.add_conditional_edges("recollect", final_path)
    graph.add_edge("finish", END)
    graph.add_edge("template", END)
    return graph.compile()
