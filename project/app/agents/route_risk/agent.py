"""Owner A: Route Risk agent (Agent 3). Weighs time cost against reported exposure and drafts advice.

Reads only orchestrator-owned tool output and context from the case record:
``route_tools`` (route id, time, distance, exposure_count), ``route_context``
(mode, time of day, viewer language; the extra-time limit is removed for now) and
``evidence_quality`` (Integrity's corridor assessment, copied by the
orchestrator). Writes only its own ``route_risk`` section. The Integrity agent
audits every draft; the orchestrator allows one revision, then falls back to a
fixed template built from tool output.

Two drafting paths, both in the viewer's language:
* deterministic (default): plain code over the tool output, always available;
* model-backed (opt-in): a Groq-hosted model drafts, and any draft that fails
  the same checks the audit applies is replaced by the deterministic draft, so
  a bad model output costs nothing but the call.

On a revision (the previous draft was rejected), the agent reads Integrity's
structured message (verdict, reasons, required) and acts on it: the model is
told what to fix, and the deterministic path drops to its most conservative
wording.
"""

import json
from typing import ClassVar

from app.agents.base import Agent, LLMClient
from app.agents.route_risk.prompts import LANGUAGE_NAMES, REVISION_NOTE, SYSTEM_PROMPT
from app.core.i18n import t
from app.modules.journeys.reasoning import (
    AUDIT_FIELDS,
    rules_pick,
    label_route,
    still_passes_sentence,
    template_advice,
)
from app.shared.schemas.agent_message import AgentMessage, RouteRiskOutput
from app.shared.schemas.case_record import CaseRecord, RouteToolOutput
from app.shared.schemas.common import AgentName

# In the rule-written draft: a lower-exposure route within this much extra time
# is "too small a difference", beyond it a trade-off to choose.
MIN_ALLOWANCE_MINUTES = 5.0
ALLOWANCE_FRACTION = 0.3
_EVIDENCE_KEYS = {"insufficient": "route_evidence_insufficient", "limited": "route_evidence_limited",
                  "sufficient": "route_evidence_sufficient"}


def _quality(evidence_quality: str | None) -> str | None:
    return evidence_quality if evidence_quality in _EVIDENCE_KEYS else None


def draft_advice(tools: list[RouteToolOutput], *, language: str = "en",
                 evidence_quality: str | None = None, unavoidable_areas: int = 0) -> tuple[str, str | None]:
    """Deterministic draft and the suggested route id.

    The route scorer decides which route, if any, is suggested; the draft
    explains that decision for this traveller and never makes its own.
    """
    if not tools:
        return t("route_advice_no_routes", language), None
    fastest = min(tools, key=lambda r: (r.time_minutes, r.route_id))
    lowest = next((r for r in tools if r.lowest_exposure),
                  min(tools, key=lambda r: (r.exposure_count, r.time_minutes, r.route_id)))
    suggested = next((r for r in tools if r.suggested), None)
    fast, low = label_route(fastest.route_id, language), label_route(lowest.route_id, language)
    nothing = suggested is None and lowest.exposure_count == 0 and fastest.exposure_count == 0
    parts: list[str] = []
    if suggested is not None:
        extra = max(1, round(suggested.time_minutes - fastest.time_minutes))
        # When an even lower route exists but needs a long detour, say so
        # rather than calling the suggested one the lowest overall.
        key = "route_advice_suggest" if suggested.route_id == lowest.route_id else "route_advice_suggest_within"
        parts.append(t(key, language).format(
            lowest=label_route(suggested.route_id, language), count=suggested.exposure_count, fastest=fast,
            fastest_count=fastest.exposure_count, extra=extra, other=low))
    elif nothing:
        parts.append(t("route_advice_none", language).format(fastest=fast, minutes=max(1, round(fastest.time_minutes))))
    elif lowest.route_id == fastest.route_id:
        parts.append(t("route_advice_same", language).format(fastest=fast, count=fastest.exposure_count))
    else:
        extra = lowest.time_minutes - fastest.time_minutes
        allowance = max(MIN_ALLOWANCE_MINUTES, fastest.time_minutes * ALLOWANCE_FRACTION)
        key = "route_advice_not_worth" if extra <= allowance else "route_advice_tradeoff"
        parts.append(t(key, language).format(lowest=low, count=lowest.exposure_count, fastest=fast,
                                             fastest_count=fastest.exposure_count, extra=max(1, round(extra))))
    if unavoidable_areas:
        parts.append(t("route_advice_unavoidable", language))
    quality = _quality(evidence_quality)
    # "None passes a reported area" already says not enough data; do not repeat it.
    if quality and not (quality == "insufficient" and nothing):
        parts.append(t(_EVIDENCE_KEYS[quality], language))
    parts.append(t("route_advice_caveat", language))
    return " ".join(parts), suggested.route_id if suggested else None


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
            from app.agents.groq_client import GroqChatClient

            return cls(GroqChatClient(core.groq_api_key.get_secret_value(), journeys.route_advice_model,
                                      SYSTEM_PROMPT))
        return cls()

    def run(self, case_record: CaseRecord) -> AgentMessage:
        tools, context = case_record.route_tools, case_record.route_context
        language = context.language if context else "en"
        audit = case_record.integrity
        # A rejection from Integrity: its verdict, or (stub audits) a failed pass flag.
        revising = case_record.route_risk is not None and audit is not None and (
            audit.verdict == "reject" or (audit.verdict is None and not audit.passed))
        if revising and self._llm is None:
            # The deterministic draft was rejected (it should never be): fall
            # back to the plainest statement the tool output supports.
            advice = " ".join([template_advice([r.model_dump() for r in tools], language),
                               t("route_advice_caveat", language)])
        else:
            advice, _ = draft_advice(tools, language=language,
                                     evidence_quality=case_record.evidence_quality,
                                     unavoidable_areas=context.unavoidable_areas if context else 0)
        pick, by_model = rules_pick([r.model_dump() for r in tools]), False
        passed = next((r.exposure_count for r in tools if r.route_id == pick), 0)
        if passed:
            advice = f"{advice} {still_passes_sentence(passed, language)}"
        if self._llm is not None and tools:
            drafted = self._model_draft(case_record, language, revising)
            if drafted is not None:
                (advice, pick), by_model = drafted, True
        return self._message(case_record, RouteRiskOutput(
            advice=advice, recommended_route_id=pick, by_model=by_model))

    def _model_draft(self, case_record: CaseRecord, language: str, revising: bool) -> tuple[str, str] | None:
        """The model's advice and route pick, or None when it gave no usable reply.

        Integrity audits it: a rejected draft comes back once with the reasons
        (proposal 6.2), so nothing is filtered out here first.
        """
        tool_rows = [r.model_dump(include=AUDIT_FIELDS) for r in case_record.route_tools]
        rules = rules_pick(tool_rows)
        allowed = [r.route_id for r in case_record.route_tools if r.allowed] or [rules]
        # Ready-made wording the model copies rather than builds: each route's
        # name, and the sentence saying it still passes reported areas.
        for row in tool_rows:
            row["name"] = label_route(str(row["route_id"]), language)
            if row["exposure_count"]:
                row["still_passes_sentence"] = still_passes_sentence(int(row["exposure_count"]), language)
        context = case_record.route_context
        payload: dict[str, object] = {"routes": tool_rows, "allowed_route_ids": allowed, "rules_choice": rules}
        if context is not None:
            payload["situation"] = {
                "mode": context.mode, "time_of_day": context.time_period,
                "extra_time_choice": context.extra_time,
                "start_or_destination_in_reported_area": context.unavoidable_areas > 0,
            }
        quality = _quality(case_record.evidence_quality)
        if quality:
            payload["evidence_quality"] = quality
        # What every draft has to say, spelled out so none is left to chance.
        required = [t("lowest_reported_exposure", language)]
        if tool_rows and all(row.get("exposure_count") == 0 for row in tool_rows):
            required.append(t("not_enough_data", language))
        # Whichever allowed route is picked, the same sentence is due.
        passes = {row.get("still_passes_sentence") for row in tool_rows if row["route_id"] in allowed}
        if len(passes) == 1 and None not in passes:
            required.append(passes.pop())
        payload["must_include_exactly"] = required
        payload["language"] = {
            "write_in": LANGUAGE_NAMES.get(language, "English"),
            "approved_phrase": t("lowest_reported_exposure", language),
            "not_enough_data_phrase": t("not_enough_data", language),
        }
        prompt = json.dumps(payload, ensure_ascii=False)
        audit = case_record.integrity
        if revising and audit is not None:
            prompt += "\n" + REVISION_NOTE.format(
                reasons=", ".join(audit.reasons or [audit.reason])[:120], required=(audit.required or "")[:300])
        try:
            reply = json.loads(self._llm.complete(prompt))  # type: ignore[union-attr]
            advice = str(reply["advice"]).strip()
            declared = reply.get("recommended_route_id")
        except Exception:
            return None
        # A pick outside the allowed routes is passed on for Integrity to reject.
        if not advice or not isinstance(declared, str):
            return None
        return advice, declared[:64]
