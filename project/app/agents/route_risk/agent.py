"""Owner A: fixed Route Risk advice; no routing, scoring, or inference calls."""

from typing import ClassVar

from app.agents.base import Agent
from app.shared.schemas.agent_message import AgentMessage, RouteRiskOutput
from app.shared.schemas.case_record import CaseRecord
from app.shared.schemas.common import AgentName


class RouteRiskAgent(Agent):
    """Propose only route_risk; never claim actual conditions were assessed."""

    name: ClassVar[AgentName] = "route_risk"

    def run(self, case_record: CaseRecord) -> AgentMessage:
        return self._message(case_record, RouteRiskOutput(
            advice="STUB: lowest reported exposure; not enough data to assess actual conditions.",
        ))
