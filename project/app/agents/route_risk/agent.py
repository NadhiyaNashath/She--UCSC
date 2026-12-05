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
shown its rejected draft and told what to fix, and the deterministic path drops to its most conservative
wording.
"""

import json
import re
from typing import ClassVar, Literal, Protocol

from app.agents.base import Agent
from app.agents.groq_client import RouteLLMError
from app.agents.route_risk.prompts import LANGUAGE_NAMES, REJECTED_DRAFT_NOTE, REVISION_NOTE, SYSTEM_PROMPT
from app.core.i18n import t
from app.modules.journeys.agent_tools import (
    ANSWER,
    TOOL_GUIDE,
    model_functions,
    route_tool_registry,
    run_tool,
)
from app.modules.journeys.reasoning import (
    MAX_ADVICE_CHARS,
    comparisons,
    label_route,
    prompt_row,
    rules_pick,
    template_advice,
)
from app.shared.schemas.agent_message import AgentMessage, RouteRiskOutput
from app.shared.schemas.case_record import CaseRecord, RouteToolOutput
from app.shared.schemas.common import AgentName

# Each tool call is another model call, so the agent investigates within limits.
MAX_TOOL_CALLS = 3
# What the model sees of each route before it chooses to look closer.
SUMMARY_FIELDS = {"route_id", "time_minutes", "extra_minutes", "distance_km", "exposure_count", "suggested",
                  "lowest_exposure", "allowed"}
_EVIDENCE_KEYS = {"insufficient": "route_evidence_insufficient", "limited": "route_evidence_limited",
                  "sufficient": "route_evidence_sufficient"}


_SENTENCE = re.compile(r"(?<=[.!?])\s+")
_LOWEST_CLAIM = re.compile(r"\blowest\b[^.!?]*\bexposure\b", re.IGNORECASE)


def _reasons_only(advice: str, language: str) -> str:
    """The model's advice, line by line, without any sentence saying what has the
    lowest exposure."""
    phrase = t("lowest_reported_exposure", language).lower()

    def reasons(line: str) -> str:
        text = " ".join(s for s in _SENTENCE.split(line.strip())
                        if s and phrase not in s.lower() and not _LOWEST_CLAIM.search(s))
        return text if not text or text[-1] in ".!?" else f"{text}."

    return "\n".join(filter(None, map(reasons, advice.splitlines())))


def _exposure_statement(routes: list[RouteToolOutput], pick: str, language: str) -> str:
    """Which route has the lowest reported exposure, said from tool output.

    The approved phrase must be in every advice. Left to the model, it claimed it
    for whichever route it picked, so the app states it instead.
    """
    lowest = next((r for r in routes if r.lowest_exposure), None) or min(
        routes, key=lambda r: (r.exposure_count, r.area_distance_km, r.time_minutes, r.route_id))
    return t("route_lowest_this" if pick == lowest.route_id else "route_lowest_other", language)


class ToolCallingClient(Protocol):
    """A model client that can be offered functions to call."""

    def complete(self, prompt: str, functions: list[dict] | None = None) -> str:
        """The reply as JSON text; a function call is {"tool": name, "args": {...}}."""
        ...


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
    nothing = suggested is None and all(r.exposure_count == 0 for r in tools)
    parts: list[str] = []
    if len(tools) > 1 and nothing:
        # Said on its own: there is no evidence or unavoidable area to add.
        return t("route_advice_none", language).format(
            fastest=fast, minutes=max(1, round(fastest.time_minutes))), None
    if len(tools) == 1:
        parts.append(t("route_advice_only", language).format(
            fastest=fast, minutes=max(1, round(fastest.time_minutes)), count=fastest.exposure_count))
    elif suggested is not None:
        extra = max(1, round(suggested.time_minutes - fastest.time_minutes))
        # When an even lower route exists but needs a long detour, say so
        # rather than calling the suggested one the lowest overall.
        key = "route_advice_suggest" if suggested.route_id == lowest.route_id else "route_advice_suggest_within"
        parts.append(t(key, language).format(
            lowest=label_route(suggested.route_id, language), count=suggested.exposure_count, fastest=fast,
            fastest_count=fastest.exposure_count, extra=extra, other=low))
    elif lowest.route_id == fastest.route_id:
        parts.append(t("route_advice_same", language).format(fastest=fast, count=fastest.exposure_count))
    elif lowest.exposure_count >= fastest.exposure_count:
        # It only keeps further from the same number of areas.
        parts.append(t("route_advice_same_count", language).format(
            lowest=low, count=lowest.exposure_count, fastest=fast, fastest_count=fastest.exposure_count,
            extra=max(1, round(lowest.time_minutes - fastest.time_minutes))))
    else:
        # Fewer areas, but more time than was chosen: the traveller decides.
        parts.append(t("route_advice_tradeoff", language).format(
            lowest=low, count=lowest.exposure_count, fastest=fast, fastest_count=fastest.exposure_count,
            extra=max(1, round(lowest.time_minutes - fastest.time_minutes))))
    if unavoidable_areas:
        parts.append(t("route_advice_unavoidable", language))
    quality = _quality(evidence_quality)
    # Too little data is said once, by the app, not again here.
    if quality and quality != "insufficient":
        parts.append(t(_EVIDENCE_KEYS[quality], language))
    parts.append(t("route_advice_caveat", language))
    return " ".join(parts), suggested.route_id if suggested else None


class RouteRiskAgent(Agent):
    """Propose only route_risk. Never claims actual conditions were assessed."""

    name: ClassVar[AgentName] = "route_risk"

    def __init__(self, llm: ToolCallingClient | None = None) -> None:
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
        pick, by_model, calls = rules_pick([r.model_dump() for r in tools]), False, []
        failure = None
        # With one route there is nothing to choose or explain, and with nothing
        # reported on any, a model only adds claims the reports cannot support.
        if self._llm is not None and len(tools) > 1 and any(r.exposure_count for r in tools):
            drafted = self._model_draft(case_record, language, revising)
            if isinstance(drafted, str):
                failure = drafted
            else:
                (advice, pick, calls), by_model = drafted, True
        return self._message(case_record, RouteRiskOutput(
            advice=advice, recommended_route_id=pick, by_model=by_model, model_failure=failure, tool_calls=calls))

    def _model_draft(self, case_record: CaseRecord, language: str,
                     revising: bool) -> tuple[str, str, list[str]] | Literal["unavailable", "unusable"]:
        """The model's advice, route pick and the tools it called, or why there is none.

        With several allowed routes the model investigates first, calling its own
        tools at least once and up to ``MAX_TOOL_CALLS`` times. With one there is
        nothing to decide, so it is given the facts and only the answer. The same happens, once, when its
        reply during an investigation is refused. A revision gets what it had
        learnt, for one further call. Integrity audits the result: a rejected
        draft comes back once with the reasons (proposal 6.2).
        """
        routes = case_record.route_tools
        every = [prompt_row(r) for r in routes]
        rules = rules_pick(every)
        allowed = [r.route_id for r in routes if r.allowed] or [rules]
        # One allowed route: nothing to look into.
        investigate = len(allowed) > 1
        registry = route_tool_registry(routes)
        calls: list[str] = []
        results: list[dict] = []
        previous = case_record.route_risk
        if revising and previous is not None:
            # Deterministic, so asking again costs nothing and says the same.
            for label in previous.tool_calls:
                name, _, ids = label.partition(":")
                args = dict(zip(TOOL_GUIDE.get(name, {}).get("args", []), ids.split(","), strict=False))
                again, result = run_tool(registry, name, args)
                calls.append(again)
                results.append(result)
        context = case_record.route_context
        payload: dict[str, object] = {
            # While investigating, details come from the tools the model chooses.
            "routes": [{k: v for k, v in row.items() if k in SUMMARY_FIELDS} for row in every]
            if investigate else every,
            "allowed_route_ids": allowed, "rules_choice": rules,
            # For each route it may recommend, what there is to say about it.
            "comparisons": [comparisons(every, route_id, language) for route_id in allowed],
        }
        if len(allowed) == 1:
            # The choice is already made. Told why, the model need not look for
            # advantages the route does not have.
            fewer = any(r.suggested and r.route_id == allowed[0] for r in routes)
            payload["why_only_this_route"] = (
                "it passes fewer reported areas than any quicker route" if fewer
                else "it is the quickest within the traveller's extra time, passing no more reported areas "
                "than any other route within it")
        if context is not None:
            payload["situation"] = {
                "mode": context.mode, "time_of_day": context.time_period,
                "extra_time_choice": context.extra_time,
                "start_or_destination_in_reported_area": context.unavoidable_areas > 0,
            }
        quality = _quality(case_record.evidence_quality)
        if quality:
            payload["evidence_quality"] = quality
        payload["language"] = {
            "write_in": LANGUAGE_NAMES.get(language, "English"),
            # The traveller sees route cards, not numbers: one name for the pick.
            "this_route": t("route_this", language),
        }
        audit = case_record.integrity
        rejected = ""
        if revising and previous is not None and previous.by_model:
            # Without its own words the model cannot tell which claim to drop.
            # The app's closing sentence is left off: the model must never write it.
            statement = _exposure_statement(routes, previous.recommended_route_id or "", language)
            rejected = previous.advice.removesuffix(statement).strip()[:MAX_ADVICE_CHARS]
        for _ in range(MAX_TOOL_CALLS + 2):  # the lookups, the answer, one more if refused
            left = MAX_TOOL_CALLS - len(calls) if investigate and not revising else 0
            if investigate:
                payload["tool_calls_left"], payload["tool_results"] = max(0, left), results
            # The summary cannot say why one route is better, so between several
            # routes the model looks at least once before it may answer.
            may_answer = left <= 0 or bool(calls)
            prompt = json.dumps(payload, ensure_ascii=False)
            if revising and audit is not None:
                prompt += "\n" + REVISION_NOTE.format(
                    reasons=", ".join(audit.reasons or [audit.reason])[:120], required=(audit.required or "")[:300])
                if rejected:
                    prompt += "\n" + REJECTED_DRAFT_NOTE.format(draft=json.dumps(rejected, ensure_ascii=False))
            try:
                reply = json.loads(self._llm.complete(prompt, model_functions(left > 0, may_answer)))  # type: ignore[union-attr]
                if reply.get("tool") == ANSWER:
                    reply = reply["args"]
                if "tool" in reply and "advice" not in reply:
                    if left <= 0:
                        return "unusable"  # asked for more than it was allowed
                    label, result = run_tool(registry, reply["tool"], reply.get("args"))
                    calls.append(label)
                    results = [*results, result]
                    continue
                advice = str(reply["advice"]).strip()
                declared = reply.get("recommended_route_id")
            except RouteLLMError as error:
                if not error.rejected_reply:
                    return "unavailable"
                if not investigate:
                    return "unusable"
                # Mostly an answer given before it was offered: ask for just that.
                investigate = False
                payload["routes"], payload["tool_calls_left"] = every, 0
                continue
            except Exception:
                return "unusable"
            advice = _reasons_only(advice, language)
            # A pick outside the allowed routes is passed on for Integrity to reject.
            if not advice or not isinstance(declared, str):
                return "unusable"
            return f"{advice}\n{_exposure_statement(routes, declared, language)}", declared[:64], calls
        return "unusable"
