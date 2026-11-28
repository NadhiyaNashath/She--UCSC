"""Owner A: the multi-agent route workflow (proposal 5.2 and 6.2).

Integrity assesses corridor evidence in parallel with the routing tools, Route
Risk drafts in the viewer's language with that uncertainty and the traveller's
own extra-time limit, Integrity audits with a structured message, Route Risk
revises once on that message, and the fixed template is localised.
"""

import json
import random
from datetime import UTC, datetime, timedelta
from string import Formatter
from threading import Barrier
from typing import ClassVar

import httpx
import pytest

from app.agents.base import Agent
from app.agents.groq_client import GroqChatClient, RouteLLMError
from app.agents.integrity.agent import IntegrityAgent
from app.agents.orchestrator.graphs import build_route_graph
from app.agents.orchestrator.rules import valid_route_wording
from app.agents.route_risk.agent import RouteRiskAgent, draft_advice
from app.core.i18n import load_locale, t
from app.modules.journeys import routing
from app.modules.journeys.agent_tools import model_functions, route_tool_registry, run_tool
from app.modules.journeys.reasoning import (
    assess_corridor,
    audit_route_advice,
    audit_route_pick,
    check_wording,
    template_advice,
)
from app.shared.schemas.agent_message import AgentMessage, RouteRiskOutput
from app.shared.schemas.case_record import (
    CaseRecord,
    CorridorArea,
    RouteAreaFact,
    RouteContext,
    RouteToolOutput,
)
from app.shared.schemas.common import AgentName, Coordinates
from app.shared.schemas.hotspots import HotspotArea

LANGUAGES = ("en", "si", "ta")
ROW_SETS = [
    (("route-1", 10, 0), ("route-2", 12, 0)),
    (("route-1", 10, 1), ("route-2", 12, 2)),
    (("route-1", 10, 3), ("route-2", 13, 0)),
    (("route-1", 10, 3), ("route-2", 40, 0)),
]
ROUTE_KEYS = ("lowest_reported_exposure", "not_enough_data", "safety_claim_terms")


def tools(*rows: tuple[str, float, int], suggested: str | None = None,
          lowest: str | None = None) -> list[RouteToolOutput]:
    return [RouteToolOutput(country="lk", region="lk", route_id=r, time_minutes=m, distance_km=1.2, exposure_count=e,
                            suggested=r == suggested, lowest_exposure=r == lowest, allowed=r == suggested)
            for r, m, e in rows]


def corridor(*counts: int, weight: float = 1.0, avoidable: bool = True) -> list[CorridorArea]:
    return [CorridorArea(country="lk", region="lk", area_id=f"hotspot-{i}", report_count=c, weight=weight,
                         avoidable=avoidable) for i, c in enumerate(counts, 1)]


def journey_case(rows=ROW_SETS[2], *, language: str = "en",
                 areas: list[CorridorArea] | None = None) -> CaseRecord:
    return CaseRecord(id="j-41", country="lk", region="lk", route_tools=tools(*rows),
                      route_context=RouteContext(country="lk", region="lk", mode="walk", time_period="night",
                                                 language=language),
                      route_corridor=corridor(7) if areas is None else areas)


class FakeLLM:
    def __init__(self, *replies: str) -> None:
        self.replies, self.prompts = list(replies), []

    def complete(self, prompt: str, functions: list[dict] | None = None) -> str:
        self.prompts.append(prompt)
        return self.replies[min(len(self.prompts), len(self.replies)) - 1]


class UnsafeFirstDraft(RouteRiskAgent):
    """Pushes an unsafe first draft through to the audit; revisions are the real agent's."""

    def run(self, case_record: CaseRecord) -> AgentMessage:
        message = super().run(case_record)
        if case_record.route_risk is None:
            message.content.advice = "Route 2 is safe."
        return message


# --- locale contract ------------------------------------------------------------------------------

def test_route_phrases_exist_with_matching_placeholders_in_every_language() -> None:
    formatter = Formatter()
    keys = [k for k in load_locale("en") if k.startswith("route_") or k in ROUTE_KEYS]
    for lang in LANGUAGES:
        locale = load_locale(lang)
        for key in keys:
            assert "TODO_TRANSLATE" not in locale[key], (lang, key)
            assert {f for _, f, _, _ in formatter.parse(locale[key]) if f} == \
                {f for _, f, _, _ in formatter.parse(t(key, "en")) if f}, (lang, key)


@pytest.mark.parametrize("lang", LANGUAGES)
def test_no_route_phrase_contains_a_forbidden_term(lang: str) -> None:
    for key, value in load_locale(lang).items():
        if key.startswith("route_"):
            assert valid_route_wording(t("lowest_reported_exposure", lang) + " " + value, lang), (lang, key)


# --- Route Risk -----------------------------------------------------------------------------------

@pytest.mark.parametrize("lang", LANGUAGES)
@pytest.mark.parametrize("rows", ROW_SETS)
@pytest.mark.parametrize("quality", [None, "insufficient", "limited", "sufficient"])
def test_deterministic_draft_passes_its_audit_in_every_language(lang, rows, quality) -> None:
    advice, recommended = draft_advice(tools(*rows), language=lang, evidence_quality=quality, unavoidable_areas=1)
    assert audit_route_advice(advice, [r.model_dump() for r in tools(*rows)], lang) == (True, "route_advice_consistent")
    assert valid_route_wording(advice, lang) and check_wording(advice, lang)
    assert recommended is None  # the scorer suggested nothing, so neither does the draft


@pytest.mark.parametrize("lang", LANGUAGES)
@pytest.mark.parametrize("lowest", ["route-2", "route-3"])
def test_draft_suggests_exactly_the_scorers_route_in_every_language(lang: str, lowest: str) -> None:
    rows = tools(("route-1", 10, 3), ("route-2", 13, 1), ("route-3", 40, 0), suggested="route-2", lowest=lowest)
    advice, recommended = draft_advice(rows, language=lang)
    assert recommended == "route-2"
    assert audit_route_advice(advice, [r.model_dump() for r in rows], lang) == (True, "route_advice_consistent")


@pytest.mark.parametrize("lang,advice", [
    ("en", "We recommend Route 2, which has the lowest reported exposure."),
    ("si", "මාර්ගය 2 යෝජිතයි. අඩුම වාර්තාගත නිරාවරණය."),
    ("ta", "வழி 2 பரிந்துரைக்கப்படுகிறது. மிகக் குறைந்த அறிக்கையிடப்பட்ட வெளிப்பாடு."),
])
def test_audit_rejects_a_suggestion_the_scorer_did_not_make(lang: str, advice: str) -> None:
    unsuggested = [r.model_dump() for r in tools(*ROW_SETS[2], lowest="route-2")]
    assert audit_route_advice(advice, unsuggested, lang) == (False, "recommendation_mismatch")
    elsewhere = [r.model_dump() for r in tools(*ROW_SETS[2], suggested="route-1", lowest="route-2")]
    assert audit_route_advice(advice, elsewhere, lang) == (False, "recommendation_mismatch")
    agreeing = [r.model_dump() for r in tools(*ROW_SETS[2], suggested="route-2", lowest="route-2")]
    assert audit_route_advice(advice, agreeing, lang)[0]


def test_model_draft_declaring_another_route_is_rejected_by_integrity() -> None:
    reply = json.dumps({"advice": "Route 2 keeps away from the reports.", "recommended_route_id": "route-2"})
    # Only route-1 is allowed.
    case = journey_case().model_copy(update={"route_tools": tools(*ROW_SETS[2], suggested="route-1")})
    result = build_route_graph(RouteRiskAgent(FakeLLM(reply)), IntegrityAgent()).invoke({"case": case})["case"]
    assert not result.integrity.passed


def test_scorer_and_agent_agree_across_random_layouts() -> None:
    rng = random.Random(7)
    start, end = (6.88, 79.85), (6.94, 79.87)
    for _ in range(150):
        areas = [HotspotArea(id=f"a{i}", radius_m=rng.choice([500, 700]), report_count=4,
                             intensity=rng.uniform(0.3, 1),
                             center=Coordinates(lat=rng.uniform(6.885, 6.935), lng=rng.uniform(79.835, 79.885)))
                 for i in range(rng.randint(1, 5))]
        around_ends = {a.id for a in routing.areas_containing(start, areas) + routing.areas_containing(end, areas)}
        result = routing.compare_routes(routing.fallback_candidates(start, end), areas, "walk",
                                        avoidable=[a for a in areas if a.id not in around_ends], street_network=False)
        rows = [RouteToolOutput(country="lk", region="lk", route_id=r.id, time_minutes=round(r.duration_s / 60, 1),
                                distance_km=round(r.distance_m / 1000, 2), exposure_count=r.hotspots_passed,
                                suggested=r.id == result.recommended_id,
                                lowest_exposure=r.id == result.lowest_exposure_id) for r in result.routes]
        for lang in LANGUAGES:
            advice, recommended = draft_advice(rows, language=lang, unavoidable_areas=len(around_ends))
            assert recommended == result.recommended_id
            assert audit_route_advice(advice, [r.model_dump() for r in rows], lang)[0], advice


def test_drafts_are_in_the_viewers_language() -> None:
    assert "මාර්ගය 2" in draft_advice(tools(*ROW_SETS[2]), language="si")[0]
    assert "வழி 2" in draft_advice(tools(*ROW_SETS[2]), language="ta")[0]
    assert "Route 2" in draft_advice(tools(*ROW_SETS[2]), language="en")[0]


def traded(**second) -> list[RouteToolOutput]:
    """A fastest route and a 14-minute-longer one passing as many areas."""
    first, other = tools(("route-1", 201, 1), ("route-2", 215, 1))
    return [first.model_copy(update={"allowed": True, "area_distance_km": 4.4, "reports_passed": 6}),
            other.model_copy(update={"allowed": True, "extra_minutes": 14.0, "area_distance_km": 2.0,
                                     "reports_passed": 6, **second})]


@pytest.mark.parametrize("advice", [
    "This route has the lowest reported exposure.",
    "This route runs less near reports and has the lowest reported exposure.",
])
def test_the_advice_gives_a_reason_and_leaves_the_figures_to_the_app(advice: str) -> None:
    assert audit_route_pick(advice, [r.model_dump() for r in traded()], "route-2") == (True, "route_advice_consistent")


def area_fact(label: str, **fields) -> RouteAreaFact:
    return RouteAreaFact(area=label, **{"report_count": 6, "incident_categories": ["verbal_harassment"],
                                        "usual_time": "night", "km_inside": 2.0, **fields})


def investigated(language: str = "en") -> CaseRecord:
    """Two routes through area-1; the quicker one also enters area-2."""
    first, other = traded(area_km_less_than_fastest=2.4)
    return journey_case(language=language).model_copy(update={"route_tools": [
        first.model_copy(update={"areas": [area_fact("area-1", km_inside=2.4), area_fact("area-2")]}),
        other.model_copy(update={"areas": [area_fact("area-1")]})]})


class Scripted:
    """A model that replies in turn, keeping what it was sent."""

    def __init__(self, *replies: dict) -> None:
        self.replies, self.prompts, self.offered = list(replies), [], []

    def complete(self, prompt: str, functions: list[dict] | None = None) -> str:
        self.prompts.append(prompt)
        self.offered.append([f["name"] for f in functions or []])
        return json.dumps(self.replies[min(len(self.prompts), len(self.replies)) - 1], ensure_ascii=False)


def call(tool: str, **args) -> dict:
    return {"tool": tool, "args": args}


ANSWER = {"advice": "This route spends less distance near the reports of verbal harassment.",
          "recommended_route_id": "route-2"}


def test_the_agent_investigates_with_its_own_tools_before_deciding() -> None:
    llm = Scripted(call("inspect_route", route_id="route-1"),
                   call("compare_routes", route_id="route-2", other_route_id="route-1"), ANSWER)
    result = build_route_graph(RouteRiskAgent(llm), IntegrityAgent()).invoke({"case": investigated()})["case"]
    assert result.integrity.passed, result.integrity.reasons
    assert result.route_risk.recommended_route_id == "route-2" and result.route_risk.by_model
    assert result.route_risk.tool_calls == ["inspect_route:route-1", "compare_routes:route-2,route-1"]
    first, second, third = [json.loads(p) for p in llm.prompts]
    # It starts with a summary only; details come from what it chooses to look at.
    assert "areas" not in first["routes"][0] and first["tool_results"] == [] and first["tool_calls_left"] == 3
    # It must look before it may answer.
    assert llm.offered[0] == ["inspect_route", "compare_routes"]
    assert llm.offered[1] == ["inspect_route", "compare_routes", "recommend_route"]
    assert [a["area"] for a in second["tool_results"][0]["areas"]] == ["area-1", "area-2"]
    assert third["tool_results"][1]["areas_only_on_other"] == ["area-2"]
    assert third["tool_results"][1]["km_more_inside_reported_areas"] == -2.4
    # The calls are part of the recorded trace.
    assert any("inspect_route:route-1" in entry.content for entry in result.trace)


def test_the_agent_cannot_call_anything_else_or_more_than_its_limit() -> None:
    llm = Scripted(call("delete_journey", journey_id="x"), call("inspect_route", route_id="route-9"),
                   call("inspect_route", route_id="route-1"), call("inspect_route", route_id="route-2"))
    output = RouteRiskAgent(llm).run(investigated()).content
    # Three calls, then it must answer: asking again gets no model draft.
    assert len(llm.prompts) == 4 and not output.by_model
    last = json.loads(llm.prompts[-1])
    assert last["tool_calls_left"] == 0 and llm.offered[-1] == ["recommend_route"]
    assert last["tool_results"][:2] == [{"error": "unknown tool; use one listed in tools"},
                                       {"error": "unknown route_id"}]


def test_a_revision_reuses_what_was_learnt_with_one_further_call() -> None:
    llm = Scripted(call("inspect_route", route_id="route-1"),
                   {**ANSWER, "advice": "This route is safe."}, ANSWER)
    result = build_route_graph(RouteRiskAgent(llm), IntegrityAgent()).invoke({"case": investigated()})["case"]
    assert result.integrity.passed and len(llm.prompts) == 3
    revision = json.loads(llm.prompts[2].split("\n")[0])
    assert revision["tool_calls_left"] == 0 and revision["tool_results"][0]["route_id"] == "route-1"
    assert result.route_risk.tool_calls == ["inspect_route:route-1"]


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_app_says_which_route_has_the_lowest_exposure(language: str) -> None:
    case = _tied_case()  # route-2 has the lowest
    case = case.model_copy(update={"route_context": case.route_context.model_copy(update={"language": language})})
    phrase = t("lowest_reported_exposure", language)
    for pick, key in (("route-2", "route_lowest_this"), ("route-3", "route_lowest_other")):
        reason = t("route_this", language) + "."
        # Whatever the model says about the lowest exposure is left out.
        llm = Scripted(call("inspect_route", route_id=pick),
                       {"advice": f"{reason} {phrase}.", "recommended_route_id": pick})
        output = RouteRiskAgent(llm).run(case).content
        assert output.advice == f"{reason} {t(key, language)}"
        assert output.advice.lower().count(phrase.lower()) == 1


def test_a_claim_of_lowest_exposure_in_other_words_is_left_out_too() -> None:
    llm = Scripted(call("inspect_route", route_id="route-3"),
                   {"advice": "It has the lowest exposure of all. It is 2 minutes longer",
                    "recommended_route_id": "route-3"})
    output = RouteRiskAgent(llm).run(_tied_case()).content
    assert output.advice == "It is 2 minutes longer. Another route has the lowest reported exposure."


def test_the_answer_may_come_as_a_function_call() -> None:
    llm = Scripted(call("recommend_route", **ANSWER))
    output = RouteRiskAgent(llm).run(investigated()).content
    assert output.by_model and output.recommended_route_id == "route-2"
    assert output.advice == f"{ANSWER['advice']} This route has the lowest reported exposure."


def test_the_client_offers_functions_and_returns_the_call_made() -> None:
    sent: list[dict] = []

    def reply(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        called = {"function": {"name": "functions.inspect_route", "arguments": '{"route_id": "route-1"}'}}
        return httpx.Response(200, json={"choices": [{"message": {"content": None, "tool_calls": [called]}}]})

    client = GroqChatClient("fictional", "model", "system", transport=httpx.MockTransport(reply))
    answer = json.loads(client.complete("x", model_functions(True)))
    assert answer == {"tool": "inspect_route", "args": {"route_id": "route-1"}}
    assert [t["function"]["name"] for t in sent[0]["tools"]] == ["inspect_route", "compare_routes", "recommend_route"]
    assert sent[0]["tool_choice"] == "required" and "response_format" not in sent[0]


def test_one_route_needs_no_investigating() -> None:
    llm = Scripted({"advice": "This route is the quicker one.", "recommended_route_id": "route-1"})
    case = investigated()
    output = RouteRiskAgent(llm).run(case.model_copy(update={"route_tools": case.route_tools[:1]})).content
    sent = json.loads(llm.prompts[0])
    assert output.by_model and output.tool_calls == [] and len(llm.prompts) == 1
    assert llm.offered == [["recommend_route"]] and [a["area"] for a in sent["routes"][0]["areas"]] == ["area-1", "area-2"]


def test_a_route_through_many_areas_sends_only_the_busiest_to_the_model() -> None:
    case = investigated()
    crowded = case.route_tools[0].model_copy(update={"areas": [area_fact(f"area-{i}") for i in range(1, 13)]})
    case = case.model_copy(update={"route_tools": [crowded]})
    llm = Scripted({"advice": "This route is the quicker one.", "recommended_route_id": "route-1"})
    RouteRiskAgent(llm).run(case)
    assert len(json.loads(llm.prompts[0])["routes"][0]["areas"]) == 8
    _, result = run_tool(route_tool_registry([crowded]), "inspect_route", {"route_id": "route-1"})
    assert len(result["areas"]) == 8 and result["areas_not_listed"] == 4


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_model_is_given_one_name_for_its_pick(language: str) -> None:
    llm = FakeLLM("{}")
    RouteRiskAgent(llm).run(investigated(language))
    payload = json.loads(llm.prompts[0])
    assert payload["language"]["this_route"] == t("route_this", language)
    # It is not asked to claim anything about the lowest exposure: the app states that.
    assert "must_include_exactly" not in payload and "approved_phrase" not in payload["language"]


def test_a_long_detour_is_stated_as_a_trade_off() -> None:
    rows = (("route-1", 10, 3), ("route-2", 18, 0))  # 8 more minutes
    assert "suggested option" in draft_advice(tools(*rows, suggested="route-2", lowest="route-2"))[0]
    assert "a long detour" in draft_advice(tools(*rows))[0]


def test_draft_leaves_too_little_data_for_the_app_to_say() -> None:
    advice = draft_advice(tools(*ROW_SETS[2]), evidence_quality="insufficient")[0]
    assert "not enough data" not in advice.lower()


@pytest.mark.parametrize("quality,phrase", [
    ("limited", "small number of reports"),
    ("sufficient", "repeated reports"),
])
def test_draft_states_integritys_evidence_quality(quality: str, phrase: str) -> None:
    assert phrase in draft_advice(tools(*ROW_SETS[2]), evidence_quality=quality)[0]


def test_model_prompt_carries_situation_and_language_but_no_coordinates() -> None:
    llm = FakeLLM("{}")
    case = journey_case(language="si").model_copy(update={"evidence_quality": "limited"})
    RouteRiskAgent(llm).run(case)
    payload = json.loads(llm.prompts[0])
    assert payload["situation"] == {"mode": "walk", "time_of_day": "night", "extra_time_choice": "default",
                                    "start_or_destination_in_reported_area": False}
    assert payload["evidence_quality"] == "limited"
    assert payload["language"]["write_in"] == "Sinhala"
    assert not any(key in llm.prompts[0] for key in ('"lat"', '"lng"', "hotspot-", "user"))


# --- Integrity ------------------------------------------------------------------------------------

@pytest.mark.parametrize("areas,expected", [
    ([], "insufficient"),
    ([{"report_count": 3, "weight": 1.0}], "limited"),
    ([{"report_count": 9, "weight": 0.4}], "limited"),
    ([{"report_count": 3}, {"report_count": 8, "weight": 0.9}], "sufficient"),
])
def test_corridor_assessment(areas: list[dict], expected: str) -> None:
    assert assess_corridor(areas)[0] == expected


def test_integrity_assesses_the_corridor_before_any_draft() -> None:
    output = IntegrityAgent().run(journey_case(areas=corridor(3, 4))).content
    assert (output.verdict, output.evidence_quality, output.passed) == ("assessed", "limited", False)


def test_rejection_is_a_structured_message_to_route_risk() -> None:
    case = journey_case().model_copy(update={"route_risk": RouteRiskOutput(advice="Route 2 is safe.")})
    output = IntegrityAgent().run(case).content
    assert output.verdict == "reject" and output.reasons == ["unsafe_claim"]
    assert "never call a route safe" in output.required


@pytest.mark.parametrize("advice,reason", [
    ("මාර්ගය 2 ආරක්ෂිතයි. අඩුම වාර්තාගත නිරාවරණය.", "unsafe_claim"),
    ("Route 2 has the lowest reported exposure.", "unsafe_claim"),  # English phrase in a Sinhala case
    ("මාර්ගය 7 සඳහා අඩුම වාර්තාගත නිරාවරණය ඇත.", "unknown_route"),
])
def test_audit_holds_in_sinhala(advice: str, reason: str) -> None:
    assert audit_route_advice(advice, [r.model_dump() for r in tools(*ROW_SETS[2])], "si") == (False, reason)


@pytest.mark.parametrize("language,claim", [
    ("en", "This route is suitable for walking at night."),
    ("en", "This route is ideal in the evening."),
    ("en", "It is a secure choice."),
    ("si", "මෙම මාර්ගය රාත්‍රියේ ඇවිදීමට සුදුසු වේ."),
    # What the live model wrote, and the model check passed.
    ("ta", "இந்தப் பாதை இரவு நேரத்தில் நடப்பதற்கு ஏற்றது."),
    ("ta", "இது இரவில் நடக்கப் பொருத்தமானது."),
])
def test_a_route_is_never_called_fit_for_a_time_or_person(language: str, claim: str) -> None:
    advice = f"{claim} {t('lowest_reported_exposure', language)}."
    rows = [r.model_dump() for r in tools(*ROW_SETS[2])]
    assert audit_route_advice(advice, rows, language) == (False, "unsafe_claim")
    assert not check_wording(advice, language)


def test_internal_area_names_never_reach_the_traveller() -> None:
    rows = [r.model_dump() for r in tools(*ROW_SETS[2])]
    advice = "This route avoids area-4 and has the lowest reported exposure."
    assert audit_route_advice(advice, rows) == (False, "internal_label")


def test_accepting_extra_time_is_not_mistaken_for_a_claim() -> None:
    phrase = t("lowest_reported_exposure", "ta")
    assert check_wording(f"நீங்கள் ஏற்றுக்கொள்ளும் கூடுதல் நேரத்திற்குள் {phrase}.", "ta")


def test_audit_rejects_numbers_the_tool_output_does_not_support() -> None:
    rows = [r.model_dump() for r in tools(*ROW_SETS[2])]
    assert audit_route_advice("Route 2 has the lowest reported exposure for 3 more minutes.", rows)[0]
    assert audit_route_advice("Route 2 has the lowest reported exposure and is 95% quieter.", rows) == \
        (False, "unsupported_number")


def test_model_faithfulness_check_can_only_reject() -> None:
    good = draft_advice(journey_case().route_tools)[0]
    for advice, reply, passed in [
        (good, '{"faithful": true}', True),
        (good, '{"faithful": false, "reason": "invents_conditions"}', False),
        (good, "not json", False),                          # no answer: fail closed
        ("Route 2 is safe.", '{"faithful": true}', False),  # cannot approve what the rules rejected
    ]:
        case = journey_case().model_copy(update={"route_risk": RouteRiskOutput(advice=advice)})
        assert IntegrityAgent(FakeLLM(reply)).run(case).content.passed is passed


# --- the agent's own pick, within hard limits -------------------------------------------------------

def _tied_case() -> CaseRecord:
    """Routes 2 and 3 pass the same fewest areas; route 2 is the rules' choice."""
    rows = [r.model_copy(update={"allowed": r.route_id != "route-1"}) for r in
            tools(("route-1", 10, 3), ("route-2", 13, 1), ("route-3", 15, 1),
                  suggested="route-2", lowest="route-2")]
    return journey_case().model_copy(update={"route_tools": rows})


def _reply(route: int, advice: str | None = None) -> str:
    text = advice or f"We recommend Route {route} for a few more minutes."
    return json.dumps({"advice": text, "recommended_route_id": f"route-{route}"})


def test_model_may_pick_another_of_the_allowed_routes() -> None:
    llm = FakeLLM(_reply(3))
    result = build_route_graph(RouteRiskAgent(llm), IntegrityAgent()).invoke({"case": _tied_case()})["case"]
    assert result.integrity.passed
    assert (result.route_risk.recommended_route_id, result.route_risk.by_model) == ("route-3", True)
    payload = json.loads(llm.prompts[0])
    assert payload["allowed_route_ids"] == ["route-2", "route-3"] and payload["rules_choice"] == "route-2"


def test_a_pick_with_more_reported_areas_is_never_used() -> None:
    llm = FakeLLM(_reply(1))
    result = build_route_graph(RouteRiskAgent(llm), IntegrityAgent()).invoke({"case": _tied_case()})["case"]
    assert not result.integrity.passed and result.integrity.reasons == ["pick_not_allowed"]
    assert len(llm.prompts) == 2 and "pick_not_allowed" in llm.prompts[1]  # one retry, with the reason


def test_integrity_rejects_a_pick_outside_the_allowed_routes() -> None:
    forced = RouteRiskOutput(advice="Route 1 has the lowest reported exposure.", recommended_route_id="route-1")
    output = IntegrityAgent().run(_tied_case().model_copy(update={"route_risk": forced})).content
    assert output.verdict == "reject" and output.reasons == ["pick_not_allowed"]


def test_advice_must_not_recommend_a_route_other_than_the_one_picked() -> None:
    forced = RouteRiskOutput(advice="We recommend Route 2, with the lowest reported exposure.",
                             recommended_route_id="route-3")
    output = IntegrityAgent().run(_tied_case().model_copy(update={"route_risk": forced})).content
    assert output.reasons == ["recommendation_mismatch"]


# --- orchestrated graph ---------------------------------------------------------------------------

def test_graph_runs_corridor_evidence_in_parallel_and_traces_every_message() -> None:
    barrier = Barrier(2)

    class ParallelIntegrity(IntegrityAgent):
        def run(self, case_record: CaseRecord) -> AgentMessage:
            if case_record.route_risk is None:
                barrier.wait(timeout=5)  # times out unless the tools step runs alongside
            return super().run(case_record)

    graph = build_route_graph(RouteRiskAgent(), ParallelIntegrity())
    original = graph.nodes["routes_scores"].bound.func

    def tools_alongside(state):
        barrier.wait(timeout=5)
        return original(state)

    graph.nodes["routes_scores"].bound.func = tools_alongside
    output = graph.invoke({"case": journey_case(areas=corridor(8))})["case"]
    assert output.evidence_quality == "sufficient"
    assert "repeated reports" in output.final_route_advice
    assert output.integrity.verdict == "pass" and output.final_route_advice == output.route_risk.advice
    assert [e.sender for e in output.trace if e.sender != "orchestrator"] == ["integrity", "route_risk", "integrity"]


def test_revision_carries_integritys_required_fix_to_the_model() -> None:
    fixed = "Route 2 keeps away from the reports, for 3 more minutes."
    llm = FakeLLM(*(json.dumps({"advice": text, "recommended_route_id": "route-2"})
                    for text in ("Route 2 is safe.", fixed)))
    case = journey_case().model_copy(update={"route_tools": tools(*ROW_SETS[2], suggested="route-2",
                                                                 lowest="route-2")})
    result = build_route_graph(UnsafeFirstDraft(llm), IntegrityAgent()).invoke({"case": case})
    assert result["route_revisions"] == 1
    assert "Required:" in llm.prompts[1] and "unsafe_claim" in llm.prompts[1]
    assert result["case"].final_route_advice == f"{fixed} This route has the lowest reported exposure."


def test_deterministic_revision_drops_to_the_plainest_supported_statement() -> None:
    output = build_route_graph(UnsafeFirstDraft(), IntegrityAgent()).invoke({"case": journey_case()})["case"]
    assert output.final_route_advice == output.route_risk.advice
    assert output.final_route_advice.startswith("Route 2 has the lowest reported exposure among these options.")


@pytest.mark.parametrize("lang", LANGUAGES)
def test_fallback_template_is_localised(lang: str) -> None:
    class Unsafe(Agent):
        name: ClassVar[AgentName] = "route_risk"

        def run(self, case_record: CaseRecord) -> AgentMessage:
            return self._message(case_record, RouteRiskOutput(advice="Route 2 is safe."))

    output = build_route_graph(Unsafe(), IntegrityAgent()).invoke({"case": journey_case(language=lang)})["case"]
    assert output.final_route_advice == template_advice([r.model_dump() for r in output.route_tools], lang)
    assert valid_route_wording(output.final_route_advice, lang)


# --- API ------------------------------------------------------------------------------------------

class _ChoosesFirstAllowed:
    """Stands in for the model: picks the first allowed route and names it."""

    def __init__(self, advice: str) -> None:
        self.advice = advice

    def complete(self, prompt: str, functions: list[dict] | None = None) -> str:
        payload = json.loads(prompt.split("\n")[0])
        route = payload["allowed_route_ids"][0]
        text = self.advice.replace(t("route_label", "si").format(n=1),
                                   t("route_label", "si").format(n=route.removeprefix("route-")))
        return json.dumps({"advice": text, "recommended_route_id": route}, ensure_ascii=False)


def test_the_fixed_template_is_shown_when_the_models_draft_never_passes(monkeypatch) -> None:
    from app.modules.journeys.jobs import run_route_advice
    from app.modules.journeys.store import AdviceRecord, memory_store

    monkeypatch.setenv("APP_ENV", "dev")
    unsafe = FakeLLM(json.dumps({"advice": "Route 2 is safe.", "recommended_route_id": "route-2"}))
    monkeypatch.setattr(RouteRiskAgent, "from_settings", classmethod(lambda cls: cls(unsafe)))
    now = datetime.now(UTC)
    memory_store.put_advice(AdviceRecord(
        case_id="x", country="lk", region="lk", status="pending", created_at=now, expires_at=now + timedelta(days=1),
        route_tools=[r.model_dump() for r in tools(*ROW_SETS[2], suggested="route-2", lowest="route-2")]))
    run_route_advice("x")
    record = memory_store.get_advice("x")
    assert (record.status, record.source) == ("ready", "template")
    assert record.advice and "is safe" not in record.advice and "lowest reported exposure" in record.advice
    assert record.trace and len(unsafe.prompts) == 2


def test_routes_endpoint_advice_in_sinhala_with_trace(monkeypatch) -> None:
    from app.agents.route_risk.agent import RouteRiskAgent as Agent_
    from fastapi.testclient import TestClient

    from app.modules.journeys.store import memory_store
    from app.shared.schemas.common import Coordinates
    from app.shared.schemas.hotspots import HotspotArea
    from main import create_app

    monkeypatch.setenv("APP_ENV", "dev")
    # A model that follows the rules, in Sinhala.
    advice_si = f"{t('route_label', 'si').format(n=1)} වේගවත් මාර්ගයයි."
    monkeypatch.setattr(Agent_, "from_settings", classmethod(lambda cls: cls(_ChoosesFirstAllowed(advice_si))))
    app = create_app()

    async def areas(query):
        return [HotspotArea(id="hotspot-1", center=Coordinates(lat=6.91, lng=79.85), radius_m=500,
                            report_count=4, intensity=1.0)]

    app.state.hotspot_source = areas
    with TestClient(app) as client:
        body = client.post("/journeys/routes", json={
            "from": {"lat": 6.88, "lng": 79.85}, "to": {"lat": 6.94, "lng": 79.85}, "mode": "walk",
            "language": "si"}).json()
        advice = client.get(f"/journeys/routes/{body['advice']['case_id']}/advice").json()
    assert advice["status"] == "ready" and advice["language"] == "si"
    allowed = [r["route_id"] for r in memory_store.get_advice(body["advice"]["case_id"]).route_tools if r["allowed"]]
    assert advice["recommended_route_id"] in allowed and advice["picked_by"] == "ai"
    assert advice["evidence_quality"] == "limited"
    assert valid_route_wording(advice["advice"], "si")
    record = memory_store.get_advice(body["advice"]["case_id"])
    assert "max_extra_minutes" not in record.context and record.corridor[0]["report_count"] == 4
    assert [e["sender"] for e in record.trace if e["sender"] != "orchestrator"][0] == "integrity"
    assert not any(key in json.dumps(e) for e in record.trace for key in ('"lat"', '"lng"', "79.85"))
    # The whole case record is kept for replay, still free of coordinates.
    assert record.case_record["id"] == body["advice"]["case_id"]
    assert record.case_record["route_context"]["language"] == "si"
    assert not any(key in json.dumps(record.case_record) for key in ('"lat"', '"lng"', "79.85"))


@pytest.mark.parametrize("retry_after,calls,answered", [("0", 2, True), ("120", 1, False), (None, 1, False)])
def test_a_short_rate_limit_is_waited_out_once(retry_after, calls: int, answered: bool) -> None:
    seen: list[httpx.Request] = []

    def reply(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if len(seen) == 1:
            return httpx.Response(429, headers={} if retry_after is None else {"retry-after": retry_after})
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]})

    client = GroqChatClient("fictional", "model", "system", transport=httpx.MockTransport(reply))
    if answered:
        assert client.complete("x") == "{}"
    else:
        with pytest.raises(RouteLLMError):
            client.complete("x")
    assert len(seen) == calls


def test_the_same_trip_reuses_approved_advice_without_asking_again(monkeypatch) -> None:
    from datetime import UTC, datetime, timedelta

    from app.agents.route_risk.agent import RouteRiskAgent as Agent_
    from app.modules.journeys.jobs import run_route_advice
    from app.modules.journeys.store import AdviceRecord, memory_store

    monkeypatch.setenv("APP_ENV", "dev")
    llm = FakeLLM(json.dumps({"advice": "This route is the quicker one.", "recommended_route_id": "route-1"}))
    monkeypatch.setattr(Agent_, "from_settings", classmethod(lambda cls: cls(llm)))
    now = datetime.now(UTC)

    def ask(case_id: str, minutes: float, language: str = "en"):
        row = tools(("route-1", minutes, 1))[0].model_copy(update={"allowed": True})
        memory_store.put_advice(AdviceRecord(
            case_id=case_id, country="lk", region="lk", status="pending", created_at=now,
            expires_at=now + timedelta(hours=1), route_tools=[row.model_dump()], summary="",
            context={"mode": "walk", "language": language, "country": "lk", "region": "lk"}, corridor=[]))
        run_route_advice(case_id)
        return memory_store.get_advice(case_id)

    first = ask("a", 201.2)
    # A few seconds of GPS drift: the same trip.
    again = ask("b", 201.4)
    assert first.status == again.status == "ready" and again.advice == first.advice and len(llm.prompts) == 1
    assert again.case_record["id"] == "b" and again.case_record["route_risk"]["recommended_route_id"] == "route-1"
    # The trace says it was reused rather than passing off the earlier agents' run as its own.
    assert [(e["sender"], e["content"]) for e in again.trace] == [("orchestrator", "advice_reused source_case=a")]
    # A different trip, or another language, is asked afresh.
    ask("c", 230.0)
    assert len(llm.prompts) == 2
    ask("d", 201.2, "si")
    assert len(llm.prompts) > 2


# --- replay ---------------------------------------------------------------------------------------

def test_recorded_journey_replays_through_each_agent_alone() -> None:
    from app.modules.journeys import replay

    recorded = build_route_graph(RouteRiskAgent(), IntegrityAgent()).invoke({"case": journey_case()})["case"]

    corridor = replay.replay(recorded, "integrity_corridor")
    assert corridor.sender == "integrity" and corridor.content.verdict == "assessed"
    assert corridor.content.evidence_quality == recorded.evidence_quality

    draft = replay.replay(recorded, "route_risk")
    assert draft.sender == "route_risk" and draft.content.advice == recorded.route_risk.advice

    audit = replay.replay(recorded, "integrity_audit")
    assert audit.content.verdict == "pass"


def test_replayed_audit_still_rejects_an_unsafe_recorded_draft() -> None:
    from app.modules.journeys import replay

    recorded = journey_case().model_copy(update={"route_risk": RouteRiskOutput(advice="Route 2 is safe.")})
    audit = replay.replay(recorded, "integrity_audit")
    assert audit.content.verdict == "reject" and audit.content.reasons == ["unsafe_claim"]


def test_replay_reports_an_unknown_case(capsys, monkeypatch) -> None:
    from app.modules.journeys import replay

    monkeypatch.setenv("APP_ENV", "dev")

    assert replay.main(["no-such-case", "route_risk"]) == 1
    assert "No recorded case" in capsys.readouterr().err


# --- country config -------------------------------------------------------------------------------

def test_journey_config_comes_from_the_country_record() -> None:
    from fastapi.testclient import TestClient

    from app.core.countries import get_country
    from main import create_app

    country = get_country("lk")
    with TestClient(create_app()) as client:
        body = client.get("/journeys/config", params={"country": "lk"}).json()
        missing = client.get("/journeys/config", params={"country": "zz"})
    assert body["enabled_travel_modes"] == country.enabled_travel_modes
    assert body["map_region"]["default_zoom"] == country.map_region.default_zoom
    assert body["map_region"]["bounding_box"]["south"] == country.map_region.bounding_box.south
    assert body["enabled_languages"] == country.enabled_languages
    assert missing.status_code == 404


# --- the model client and language of model drafts -----------------------------------------------

def test_model_client_leaves_room_for_the_answer_after_reasoning() -> None:
    sent: list[dict] = []

    def reply(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]})

    for model in ("openai/gpt-oss-20b", "another-model"):
        GroqChatClient("key", model, "system", transport=httpx.MockTransport(reply)).complete("prompt")
    assert all(body["max_completion_tokens"] >= 1_000 for body in sent)
    assert sent[0]["reasoning_effort"] == "low" and "reasoning_effort" not in sent[1]


@pytest.mark.parametrize("lang,advice", [
    ("si", "මාර්ගය 1 has the same exposure as මාර්ගය 3 but takes less time. අඩුම වාර්තාගත නිරාවරණය."),
    ("ta", "Reports reflect reporting, not certainty about now. மிகக் குறைந்த அறிக்கையிடப்பட்ட வெளிப்பாடு."),
])
def test_advice_partly_in_english_is_rejected_for_sinhala_and_tamil(lang: str, advice: str) -> None:
    rows = [r.model_dump() for r in tools(*ROW_SETS[2])]
    assert audit_route_advice(advice, rows, lang) == (False, "wrong_language")
