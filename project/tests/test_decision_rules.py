"""Owner C: deterministic rule matrix, graph sequencing, and revision caps."""

from itertools import product
from threading import Barrier
from typing import ClassVar

import pytest

from app.agents.base import Agent
from app.agents.incident_analysis.agent import IncidentAnalysisAgent
from app.agents.orchestrator.graphs import build_report_graph, build_route_graph
from app.agents.orchestrator.rules import EvidenceQuality, Severity, can_revise, decide_report, valid_route_wording
from app.shared.schemas.agent_message import AgentMessage, IncidentAnalysisOutput, IntegrityOutput, RouteRiskOutput
from app.shared.schemas.case_record import CaseRecord, ReportRecord
from app.shared.schemas.common import AgentName


@pytest.fixture
def case() -> CaseRecord:
    return CaseRecord(id="stub-case", country="lk", region="stub-region", report=ReportRecord(
        id="stub-report", country="lk", region="stub-region", redacted_text="STUB fictional raw text",
    ))


@pytest.mark.parametrize("severity,quality,passed,follow", list(product(
    ("unknown", "low", "medium", "high"), ("insufficient", "sufficient"), (False, True), (False, True),
)))
def test_decision_matrix(severity: Severity, quality: EvidenceQuality, passed: bool, follow: bool) -> None:
    expected = "hold"
    if severity == "high":
        expected = "escalate"
    elif follow:
        expected = "ask_follow_up"
    elif severity != "unknown" and quality == "sufficient" and passed:
        expected = "accept"
    assert decide_report(severity, quality, passed, follow) == expected


class ScriptedIntegrity(Agent):
    """Owner C: test-local audit spy; never used by application code."""

    name: ClassVar[AgentName] = "integrity"

    def __init__(self, *, reanalyse: bool = False, pass_on: int = 0, barrier: Barrier | None = None) -> None:
        self.reanalyse, self.pass_on, self.barrier = reanalyse, pass_on, barrier
        self.seen: list[CaseRecord] = []

    def run(self, case_record: CaseRecord) -> AgentMessage:
        self.seen.append(case_record.model_copy(deep=True))
        if self.barrier is not None:
            self.barrier.wait(timeout=5)
        return self._message(case_record, IntegrityOutput(
            request_reanalysis=self.reanalyse, passed=self.pass_on > 0 and len(self.seen) >= self.pass_on,
        ))


class ScriptedRoute(Agent):
    """Owner C: test-local route draft spy."""

    name: ClassVar[AgentName] = "route_risk"

    def __init__(self, *, invalid_wording: bool = False) -> None:
        self.invalid_wording, self.calls = invalid_wording, 0

    def run(self, case_record: CaseRecord) -> AgentMessage:
        self.calls += 1
        assert case_record.route_tools
        advice = "STUB: safe route" if self.invalid_wording else f"STUB: draft {self.calls} has lowest reported exposure."
        return self._message(case_record, RouteRiskOutput(advice=advice))


def test_report_parallel_fanout_redaction_and_merge(case: CaseRecord) -> None:
    barrier = Barrier(2)
    # Deliberately fictional identifier; inspect only a boolean on failure.
    phone = "077" + "0" * 7
    case.report.redacted_text = phone

    class ParallelIncident(IncidentAnalysisAgent):
        def run(self, case_record: CaseRecord) -> AgentMessage:
            if phone in case_record.report.redacted_text or "[PHONE_1]" not in case_record.report.redacted_text:
                raise AssertionError("graph_redaction_boundary_failed")
            barrier.wait(timeout=5)
            return super().run(case_record)

    audit = ScriptedIntegrity(barrier=barrier)
    before = case.model_dump_json()
    output = build_report_graph(ParallelIncident(), audit).invoke({"case": case})["case"]
    assert output.decision == "hold"
    assert len(output.trace) == 4
    assert audit.seen[0].incident_analysis is None
    assert output.incident_analysis is not None and output.integrity is not None
    assert case.model_dump_json() == before


def test_report_reanalysis_is_capped_at_one(case: CaseRecord) -> None:
    audit = ScriptedIntegrity(reanalyse=True)
    result = build_report_graph(integrity_agent=audit).invoke({"case": case})
    assert result["report_revisions"] == 1
    assert len(audit.seen) == 2
    assert len(result["case"].trace) == 8
    assert audit.seen[1].incident_analysis is not None


@pytest.mark.parametrize("severity,follow,expected", [("high", False, "escalate"), ("low", True, "ask_follow_up")])
def test_report_graph_uses_decision_rules(case: CaseRecord, severity: Severity, follow: bool, expected: str) -> None:
    class ChosenAnalysis(IncidentAnalysisAgent):
        def run(self, case_record: CaseRecord) -> AgentMessage:
            return self._message(case_record, IncidentAnalysisOutput(severity=severity, needs_follow_up=follow))

    assert build_report_graph(incident_agent=ChosenAnalysis()).invoke({"case": case})["case"].decision == expected


def test_route_default_revises_once_then_templates_tool_output(case: CaseRecord) -> None:
    result = build_route_graph().invoke({"case": case})
    output = result["case"]
    assert result["route_revisions"] == 1
    assert len(output.trace) == 8
    assert output.route_tools[0].route_id in output.final_route_advice
    assert valid_route_wording(output.final_route_advice)
    assert output.route_risk.advice != output.final_route_advice
    assert CaseRecord.model_validate_json(output.model_dump_json()) == output


@pytest.mark.parametrize("pass_on", [1, 2])
def test_route_audits_see_current_draft(case: CaseRecord, pass_on: int) -> None:
    route, audit = ScriptedRoute(), ScriptedIntegrity(pass_on=pass_on)
    result = build_route_graph(route, audit).invoke({"case": case})
    assert route.calls == len(audit.seen) == pass_on
    assert result["route_revisions"] == pass_on - 1
    assert f"draft {pass_on}" in audit.seen[-1].route_risk.advice
    assert result["case"].final_route_advice == result["case"].route_risk.advice


def test_route_wording_rule_overrides_audit_approval(case: CaseRecord) -> None:
    route, audit = ScriptedRoute(invalid_wording=True), ScriptedIntegrity(pass_on=1)
    output = build_route_graph(route, audit).invoke({"case": case})["case"]
    assert route.calls == len(audit.seen) == 2
    assert valid_route_wording(output.final_route_advice)
    assert output.final_route_advice != output.route_risk.advice


@pytest.mark.parametrize("advice", ["safe: lowest reported exposure", "SAFE! lowest reported exposure", "STUB: not enough data"])
def test_wording_rejects_assurances_and_missing_phrase(advice: str) -> None:
    assert not valid_route_wording(advice)


def test_retry_guards_and_no_cross_run_state(case: CaseRecord) -> None:
    assert can_revise(0)
    assert not can_revise(1)
    assert not can_revise(2)
    for invalid in (-1, True, 1.5):
        with pytest.raises(ValueError):
            can_revise(invalid)  # type: ignore[arg-type]
    graph = build_report_graph()
    first = graph.invoke({"case": case})["case"]
    second = graph.invoke({"case": case})["case"]
    assert len(first.trace) == len(second.trace) == 4
    assert case.trace == []
