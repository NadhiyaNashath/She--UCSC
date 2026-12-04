"""Owner C: deterministic rule matrix, route-graph sequencing, and revision caps."""

from itertools import product
from typing import ClassVar

import pytest

from app.agents.base import Agent
from app.agents.orchestrator.graphs import build_route_graph
from app.agents.orchestrator.rules import EvidenceQuality, Severity, can_revise, decide_report, valid_route_wording
from app.shared.schemas.agent_message import AgentMessage, IntegrityOutput, RouteRiskOutput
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

    def __init__(self, *, pass_on: int = 0) -> None:
        self.pass_on = pass_on
        self.seen: list[CaseRecord] = []

    def run(self, case_record: CaseRecord) -> AgentMessage:
        self.seen.append(case_record.model_copy(deep=True))
        return self._message(case_record, IntegrityOutput(
            passed=self.pass_on > 0 and len(self.seen) >= self.pass_on,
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
    graph = build_route_graph()
    first = graph.invoke({"case": case})
    second = graph.invoke({"case": case})
    assert first["route_revisions"] == second["route_revisions"] == 1
    assert len(first["case"].trace) == len(second["case"].trace) == 8
    assert case.trace == []
