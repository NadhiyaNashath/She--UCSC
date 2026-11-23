"""Owner D: fixed Incident Analysis output; no inference or external calls."""

from typing import ClassVar

from app.agents.base import Agent
from app.shared.schemas.agent_message import AgentMessage, IncidentAnalysisOutput
from app.shared.schemas.case_record import CaseRecord
from app.shared.schemas.common import AgentName


class IncidentAnalysisAgent(Agent):
    """Propose only incident_analysis; intentionally leaves evidence unknown."""

    name: ClassVar[AgentName] = "incident_analysis"

    def run(self, case_record: CaseRecord) -> AgentMessage:
        return self._message(case_record, IncidentAnalysisOutput(
            severity="unknown", summary="STUB: no incident analysis performed.",
            needs_follow_up=False,
        ))
