"""Owner A: Route Risk agent. Weighs time cost against reported exposure and drafts advice.

Reads only ``case_record.route_tools`` (orchestrator-owned tool output: route id,
time, distance, exposure_count) and writes only its own ``route_risk`` section.
The Integrity agent audits every draft; the orchestrator allows one revision,
then falls back to a fixed template built from tool output.

Two drafting paths:
* deterministic (default): plain code over the tool output, always available;
* model-backed (opt-in): a Groq-hosted model drafts, and any draft that fails
  the same checks the audit applies is replaced by the deterministic draft, so
  a bad model output costs nothing but the call.
"""

import json
from typing import ClassVar

from app.agents.base import Agent, LLMClient
from app.agents.route_risk.prompts import REVISION_NOTE, SYSTEM_PROMPT
from app.modules.journeys.reasoning import audit_route_advice
from app.shared.schemas.agent_message import AgentMessage, RouteRiskOutput
from app.shared.schemas.case_record import CaseRecord, RouteToolOutput
from app.shared.schemas.common import AgentName

# Accept this much extra time for one fewer reported area before recommending
# the detour: the larger of 5 minutes or 30% of the fastest route.
MIN_ALLOWANCE_MINUTES = 5.0
ALLOWANCE_FRACTION = 0.3


def _name(route: RouteToolOutput) -> str:
    return f"Route {route.route_id.removeprefix('route-')}"


def _areas(count: int) -> str:
    return f"{count} reported area" + ("" if count == 1 else "s")


def draft_advice(tools: list[RouteToolOutput]) -> tuple[str, str | None]:
    """Deterministic draft and the recommended route id."""
    if not tools:
        return "Not enough data: no routes were compared, so there is no lowest reported exposure to name.", None
    fastest = min(tools, key=lambda t: (t.time_minutes, t.route_id))
    lowest = min(tools, key=lambda t: (t.exposure_count, t.time_minutes, t.route_id))
    if lowest.exposure_count == 0 and fastest.exposure_count == 0:
        return (f"Not enough data to tell these routes apart: none passes a reported area, so {_name(fastest)}, "
                f"the fastest at about {round(fastest.time_minutes)} minutes, also has the lowest reported exposure. "
                "No reports is not evidence about current conditions."), fastest.route_id
    if lowest.route_id == fastest.route_id:
        return (f"{_name(fastest)} is both the fastest and has the lowest reported exposure "
                f"({_areas(fastest.exposure_count)}). Reports show where incidents were reported, "
                "not what is happening now."), fastest.route_id
    extra = lowest.time_minutes - fastest.time_minutes
    allowance = max(MIN_ALLOWANCE_MINUTES, fastest.time_minutes * ALLOWANCE_FRACTION)
    if extra <= allowance:
        return (f"{_name(lowest)} has the lowest reported exposure ({_areas(lowest.exposure_count)} against "
                f"{_areas(fastest.exposure_count)}) for about {max(1, round(extra))} more minutes, so it is "
                "the suggested option. Reports reflect reporting, not certainty about now."), lowest.route_id
    return (f"{_name(lowest)} has the lowest reported exposure ({_areas(lowest.exposure_count)}) but takes about "
            f"{max(1, round(extra))} more minutes than {_name(fastest)} ({_areas(fastest.exposure_count)}). "
            "Choose based on how much extra time suits you; reports reflect reporting, not certainty."), lowest.route_id


class RouteRiskAgent(Agent):
    """Propose only route_risk. Never claims actual conditions were assessed."""

    name: ClassVar[AgentName] = "route_risk"

    def __init__(self, llm: LLMClient | None = None) -> None:
        self._llm = llm

    @classmethod
    def from_settings(cls) -> "RouteRiskAgent":
        """Model-backed only when explicitly enabled and a backend key exists."""
        from app.core.config import get_settings
        from app.modules.journeys.config import get_journey_settings

        journeys, core = get_journey_settings(), get_settings()
        if journeys.route_advice_llm_enabled and core.groq_api_key:
            from app.agents.route_risk.llm import GroqChatClient

            return cls(GroqChatClient(core.groq_api_key.get_secret_value(), journeys.route_advice_model,
                                      SYSTEM_PROMPT))
        return cls()

    def run(self, case_record: CaseRecord) -> AgentMessage:
        tools = case_record.route_tools
        advice, _ = draft_advice(tools)
        if self._llm is not None and tools:
            advice = self._model_draft(case_record) or advice
        return self._message(case_record, RouteRiskOutput(advice=advice))

    def _model_draft(self, case_record: CaseRecord) -> str | None:
        tool_rows = [t.model_dump(include={"route_id", "time_minutes", "distance_km", "exposure_count"})
                     for t in case_record.route_tools]
        prompt = json.dumps({"routes": tool_rows})
        audit = case_record.integrity
        if case_record.route_risk is not None and audit is not None and not audit.passed:
            prompt += "\n" + REVISION_NOTE.format(reason=audit.reason[:64])
        try:
            reply = json.loads(self._llm.complete(prompt))  # type: ignore[union-attr]
            advice = str(reply["advice"]).strip()
        except Exception:  # noqa: BLE001 - any model failure falls back to the deterministic draft
            return None
        passed, _ = audit_route_advice(advice, tool_rows)
        return advice if passed else None
