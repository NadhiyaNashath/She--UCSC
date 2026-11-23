"""Owner B: fixed Integrity audit output; no inference or external calls."""

from typing import ClassVar

from app.agents.base import Agent
from app.shared.schemas.agent_message import AgentMessage, IntegrityOutput
from app.shared.schemas.case_record import CaseRecord
from app.shared.schemas.common import AgentName


class IntegrityAgent(Agent):
    """Propose only integrity; default to an unapproved stub audit."""

    name: ClassVar[AgentName] = "integrity"

    def run(self, case_record: CaseRecord) -> AgentMessage:
        return self._message(case_record, IntegrityOutput(
            passed=False, request_reanalysis=False,
            reason="STUB: no integrity audit performed; approval withheld.",
        ))
