"""Owner B: Integrity audit. Report checks are still a stub; route-advice audit is live (owner A).

The route-advice branch runs only for route cases (a Route Risk draft and no
report). It applies the deterministic ``audit_route_advice`` tool, so a draft
that claims safety, invents a route or a count, or shows unknown as low is
rejected and sent back once. Report cases keep the unapproved stub audit.
"""

from typing import ClassVar

from app.agents.base import Agent
from app.modules.journeys.reasoning import audit_route_advice
from app.shared.schemas.agent_message import AgentMessage, IntegrityOutput
from app.shared.schemas.case_record import CaseRecord
from app.shared.schemas.common import AgentName


class IntegrityAgent(Agent):
    """Propose only integrity; default to an unapproved stub audit."""

    name: ClassVar[AgentName] = "integrity"

    def run(self, case_record: CaseRecord) -> AgentMessage:
        if case_record.report is None and case_record.route_risk is not None:
            return self._audit_route(case_record)
        return self._message(case_record, IntegrityOutput(
            passed=False, request_reanalysis=False,
            reason="STUB: no integrity audit performed; approval withheld.",
        ))

    def _audit_route(self, case_record: CaseRecord) -> AgentMessage:
        # Owner A: route advice audit (ARCHITECTURE 6.5). Fixed reason codes only.
        tools = [t.model_dump(include={"route_id", "exposure_count"}) for t in case_record.route_tools]
        passed, reason = audit_route_advice(case_record.route_risk.advice, tools)  # type: ignore[union-attr]
        return self._message(case_record, IntegrityOutput(passed=passed, request_reanalysis=False, reason=reason))
