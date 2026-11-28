"""Owner B: Integrity audit. Report checks are still a stub; route cases are live (owner A).

Route cases (no report) get two jobs from Agent 2, as in proposal section 6.2:

1. Corridor evidence assessment, run while the routing tool output is read and
   before any draft exists: how far the reported areas near the journey can be
   trusted (area report-count lookup). Verdict ``assessed`` with
   ``evidence_quality``; the orchestrator copies it onto the case for Agent 3.
2. Draft audit: the deterministic ``audit_route_advice`` tool, in the viewer's
   language. A draft that claims safety, invents a route or a number, or shows
   unknown as low is rejected with a structured message
   (verdict, reasons, required) and sent back once. Optionally, a model then
   checks faithfulness; it can only reject a draft the rules passed, never
   approve one they rejected.

Report cases keep the unapproved stub audit.
"""

import json
from typing import ClassVar

from app.agents.base import Agent, LLMClient
from app.agents.integrity.prompts import ROUTE_AUDIT_PROMPT
from app.modules.journeys.reasoning import (
    AUDIT_FIELDS,
    REQUIRED_FIX,
    assess_corridor,
    audit_route_advice,
)
from app.shared.schemas.agent_message import AgentMessage, IntegrityOutput
from app.shared.schemas.case_record import CaseRecord
from app.shared.schemas.common import AgentName


class IntegrityAgent(Agent):
    """Propose only integrity; default to an unapproved stub audit."""

    name: ClassVar[AgentName] = "integrity"

    def __init__(self, route_llm: LLMClient | None = None) -> None:
        self._route_llm = route_llm

    @classmethod
    def from_settings(cls) -> "IntegrityAgent":
        """Model faithfulness check only when explicitly enabled and a backend key exists."""
        from app.core.config import get_settings
        from app.modules.journeys.config import get_journey_settings

        journeys, core = get_journey_settings(), get_settings()
        if journeys.route_audit_llm_enabled and core.groq_api_key:
            from app.agents.groq_client import GroqChatClient

            return cls(GroqChatClient(core.groq_api_key.get_secret_value(), journeys.route_advice_model,
                                      ROUTE_AUDIT_PROMPT))
        return cls()

    def run(self, case_record: CaseRecord) -> AgentMessage:
        if case_record.report is None and case_record.route_risk is not None:
            return self._audit_route(case_record)
        if case_record.report is None and case_record.route_context is not None:
            return self._assess_corridor(case_record)
        return self._message(case_record, IntegrityOutput(
            passed=False, request_reanalysis=False,
            reason="STUB: no integrity audit performed; approval withheld.",
        ))

    def _assess_corridor(self, case_record: CaseRecord) -> AgentMessage:
        areas = [a.model_dump(include={"report_count", "weight", "avoidable"}) for a in case_record.route_corridor]
        quality, reasons = assess_corridor(areas)
        return self._message(case_record, IntegrityOutput(
            passed=False, request_reanalysis=False, reason="corridor_assessed", verdict="assessed",
            reasons=reasons, evidence_quality=quality,
        ))

    def _audit_route(self, case_record: CaseRecord) -> AgentMessage:
        # Owner A: route advice audit (ARCHITECTURE 6.5). Fixed reason codes only.
        context = case_record.route_context
        language = context.language if context else "en"
        # EXTRA TIME LIMIT (removed for now):
        # limit = context.max_extra_minutes if context else None
        rows = [t.model_dump(include=AUDIT_FIELDS) for t in case_record.route_tools]
        advice = case_record.route_risk.advice  # type: ignore[union-attr]
        # EXTRA TIME LIMIT (removed for now): limit was the fourth argument
        passed, reason = audit_route_advice(advice, rows, language)
        if passed and self._route_llm is not None and not self._faithful(advice, rows):
            passed, reason = False, "unfaithful_claim"
        return self._message(case_record, IntegrityOutput(
            passed=passed, request_reanalysis=False, reason=reason,
            verdict="pass" if passed else "reject", reasons=[] if passed else [reason],
            required=None if passed else REQUIRED_FIX.get(reason),
        ))

    def _faithful(self, advice: str, rows: list[dict]) -> bool:
        """Model judgement; any failure to answer counts as unfaithful (fail closed)."""
        try:
            reply = json.loads(self._route_llm.complete(  # type: ignore[union-attr]
                json.dumps({"routes": rows, "draft": advice}, ensure_ascii=False)))
            return reply.get("faithful") is True
        except Exception:
            return False
