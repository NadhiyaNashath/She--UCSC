"""Owner D: agent isolation, schema ownership, deterministic tools, and boundaries."""

import ast
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.agents.base import Agent, StubLLMClient, create_tool_registry
from app.agents.incident_analysis.agent import IncidentAnalysisAgent
from app.agents.integrity.agent import IntegrityAgent
from app.agents.route_risk.agent import RouteRiskAgent
from app.agents.orchestrator.trace import apply_message, run_agent
from app.core.config import PROJECT_DIR
from app.modules.hotspots.schemas import HotspotCell
from app.modules.hotspots.service import cluster_hotspots
from app.modules.journeys.service import score_route_exposure
from app.modules.reports.service import LOCATION_GRID_KM, coarsen, redact
from app.shared.schemas.agent_message import AgentMessage, IntegrityOutput
from app.shared.schemas.case_record import CaseRecord
from app.shared.schemas.common import Coordinates


@pytest.fixture
def case() -> CaseRecord:
    return CaseRecord(id="stub-case", country="lk", region="stub-region")


@pytest.mark.parametrize("agent", [IncidentAnalysisAgent(), IntegrityAgent(), RouteRiskAgent()])
def test_agent_contract(agent: Agent, case: CaseRecord) -> None:
    before = case.model_dump_json()
    message = run_agent(agent, case, agent.name)
    assert message.stub and message.content.stub
    assert message.sender == agent.name
    assert message.case_id == case.id
    assert message.receiver == "orchestrator"
    assert message.latency_ms >= 0
    assert AgentMessage.model_validate_json(message.model_dump_json()) == message
    assert case.model_dump_json() == before
    updated = apply_message(case, message)
    assert getattr(updated, agent.name) == message.content
    assert updated.decision == case.decision
    assert len(updated.trace) == 2
    assert updated.trace[0].receiver == agent.name
    assert updated.trace[1].sender == agent.name
    assert updated.trace[1].content == message.content.model_dump_json()
    assert all(entry.timestamp.tzinfo is not None for entry in updated.trace)


def test_wrong_section_or_unknown_message_fields_rejected(case: CaseRecord) -> None:
    with pytest.raises(ValidationError):
        AgentMessage(case_id=case.id, country=case.country, region=case.region,
                     sender="incident_analysis", content=IntegrityOutput())
    data = IncidentAnalysisAgent().run(case).model_dump()
    data["decision"] = "accept"
    with pytest.raises(ValidationError):
        AgentMessage.model_validate(data)


def test_agent_mutation_and_scope_forgery_rejected(case: CaseRecord) -> None:
    class MutatingAgent(IncidentAnalysisAgent):
        def run(self, case_record: CaseRecord) -> AgentMessage:
            case_record.decision = "accept"
            return super().run(case_record)

    before = case.model_dump_json()
    with pytest.raises(ValueError, match="mutating"):
        run_agent(MutatingAgent(), case, "incident_analysis")
    assert case.model_dump_json() == before
    message = IncidentAnalysisAgent().run(case)
    message.region = "other-fictional-region"
    with pytest.raises(ValueError, match="scope"):
        apply_message(case, message)
    with pytest.raises(ValueError, match="expected section"):
        run_agent(IntegrityAgent(), case, "incident_analysis")


def test_trace_is_appended_and_other_sections_survive(case: CaseRecord) -> None:
    first = apply_message(case, IncidentAnalysisAgent().run(case))
    second = apply_message(first, IntegrityAgent().run(first))
    assert second.trace[:2] == first.trace
    assert len(second.trace) == 4
    assert second.incident_analysis == first.incident_analysis
    assert not case.trace


def test_registry_is_local_and_llm_is_offline() -> None:
    registry = create_tool_registry()
    assert registry.names() == ("cluster_hotspots", "coarsen", "redact", "score_route_exposure")
    assert registry.get("redact") is redact
    registry.register("fictional-extra", redact)
    assert "fictional-extra" not in create_tool_registry().names()
    with pytest.raises(ValueError):
        registry.register("redact", redact)
    with pytest.raises(KeyError):
        registry.get("missing")
    assert "fictional input" not in StubLLMClient().complete("fictional input")
    with pytest.raises(TypeError):
        Agent()  # type: ignore[abstract]


def test_privacy_tool_placeholders_discard_inputs() -> None:
    assert "fictional input" not in redact("fictional input")
    assert "STUB" in redact("fictional input")
    # This tests the stub contract, not a real 1 km geographic transformation.
    assert LOCATION_GRID_KM == 1.0
    assert coarsen(6.123456, 81.654321) == (7.87, 80.77)
    assert coarsen(-30, -40) == (7.87, 80.77)
    with pytest.raises(ValidationError):
        coarsen(91, 0)
    with pytest.raises(ValidationError):
        coarsen(float("nan"), 0)
    assert score_route_exposure([], []).stub


@pytest.mark.parametrize("count", [0, 1, 2])
def test_hotspots_with_fewer_than_three_reports_are_hidden(count: int) -> None:
    assert cluster_hotspots([Coordinates(lat=7.87, lng=80.77)] * count) == []


def test_hotspot_minimum_cannot_be_lowered() -> None:
    points = [Coordinates(lat=7.87, lng=80.77)] * 3
    assert cluster_hotspots(points)[0].report_count == 3
    assert cluster_hotspots(points, min_reports=4) == []
    for invalid in (0, 1, 2):
        with pytest.raises(ValueError):
            cluster_hotspots(points, min_reports=invalid)
    with pytest.raises(ValidationError):
        HotspotCell(country="lk", region="stub-region", report_count=2)


def test_modules_do_not_import_other_module_internals() -> None:
    for path in (PROJECT_DIR / "app" / "modules").rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        imports: list[str] = []
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                imports.append(node.module)
            elif isinstance(node, ast.Import):
                imports.extend(alias.name for alias in node.names)
        for name in imports:
            if name.startswith("app.modules."):
                assert name.split(".")[2] == path.parent.name, f"Cross-module import: {path}: {name}"
