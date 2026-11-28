"""Owner A: deterministic route reasoning built only from tool output.

This is the explanation shown immediately with every route comparison, and the
fixed template used when the Route Risk agent's draft does not pass audit.

Two outputs:
* ``reason_codes``: stable codes the app renders in the viewer's language;
* ``summary``: one English sentence, shown with the comparison.

Wording rule (ARCHITECTURE section 8.5), in every language: say the approved
"lowest reported exposure" phrase, never claim safety, and never present
unknown as low. The approved phrase and the forbidden terms per language live
in the shared locale files (``lowest_reported_exposure``,
``safety_claim_terms``); ``check_wording`` and the route audit read them.
"""

import re
from collections.abc import Iterable
from typing import Literal

from app.core.i18n import t
from app.modules.journeys.routing import Comparison, ScoredRoute
from app.shared.schemas.hotspots import EvidenceLevel

ReasonCode = Literal[
    "recommended_lower_exposure",  # a detour lowers reported exposure enough to suggest
    "fastest_already_clear",       # the quickest way passes no reported area
    "no_better_route",             # no other route passes fewer reported areas
    "clear_route_available",       # a longer route enters no reported area
    "long_detour_left_out",        # a route passing fewer areas was too long to offer
    "no_reported_areas_nearby",    # not enough data near this journey
    "origin_in_reported_area",
    "destination_in_reported_area",
    "approximate_geometry",        # OSRM unreachable: lines, not directions
    "walking_follows_roads",       # no pedestrian profile on the routing service
]

_FORBIDDEN = re.compile(r"\bsafe(ly|r|st|ty)?\b", re.IGNORECASE)


def _claim_terms(language: str) -> list[str]:
    return [term.strip() for term in t("safety_claim_terms", language).split(",") if term.strip()]


def check_wording(text: str, language: str = "en") -> bool:
    """True when advice uses the approved phrase and never claims safety.

    English "safe" is rejected in every language, because model drafts can mix
    languages. Sinhala and Tamil terms are word stems, matched as substrings.
    """
    if t("lowest_reported_exposure", language).lower() not in text.lower() or _FORBIDDEN.search(text):
        return False
    return language == "en" or not any(term in text for term in _claim_terms(language))


def _minutes(seconds: int) -> int:
    return max(1, round(seconds / 60))


def _more_minutes(seconds: int) -> str:
    minutes = _minutes(seconds)
    return f"about {minutes} more minute" + ("" if minutes == 1 else "s")


def _areas(count: int) -> str:
    return "no reported areas" if count == 0 else f"{count} reported area" + ("" if count == 1 else "s")


def _name(route: ScoredRoute) -> str:
    return f"Route {route.id.removeprefix('route-')}"


_EVIDENCE = {
    "insufficient": "There is not enough data to show a pattern here.",
    "limited": "This is based on a small number of reports.",
    "moderate": "This is based on a moderate number of reports.",
}


def explain(comparison: Comparison, *, evidence: EvidenceLevel, any_areas: bool,
            origin_in_area: bool, destination_in_area: bool, street_network: bool,
            walking_on_roads: bool) -> tuple[list[ReasonCode], str, dict[str, str]]:
    """Return (codes, English summary, per-route English reasoning)."""
    routes = {r.id: r for r in comparison.routes}
    fastest = next(r for r in comparison.routes if r.role == "fastest") if any(
        r.role == "fastest" for r in comparison.routes) else comparison.routes[0]
    codes: list[ReasonCode] = []
    parts: list[str] = []

    if not any_areas:
        codes.append("no_reported_areas_nearby")
        parts.append(
            f"Not enough data: no reported areas are published near this journey, so {_name(fastest)}, "
            "the fastest, also has the lowest reported exposure by default. "
            "Absence of reports says nothing about actual conditions."
        )
    elif comparison.recommended_id:
        best = routes[comparison.recommended_id]
        codes.append("recommended_lower_exposure")
        how = (f"it passes {_areas(best.avoidable_passed)} you could avoid, instead of "
               f"{fastest.avoidable_passed} on the fastest route"
               if best.avoidable_passed < fastest.avoidable_passed
               else "it keeps further from reported areas than the fastest route")
        parts.append(
            f"{_name(best)} is suggested: {how}, for {_more_minutes(best.extra_duration_s)}. "
            "Reported exposure comes first: it has the lowest reported exposure of the options compared."
        )
    elif comparison.fastest_clear:
        codes.append("fastest_already_clear")
        avoidable = "no reported area that a route could avoid" if (origin_in_area or destination_in_area) \
            else "no reported areas"
        parts.append(
            f"{_name(fastest)}, the fastest, passes {avoidable}, so it also has the lowest reported "
            "exposure and there is no reason to travel further."
        )
    else:
        lowest = routes.get(comparison.lowest_exposure_id or "", fastest)
        codes.append("no_better_route")
        parts.append(
            ("No route of a reasonable length passes fewer reported areas. "
             if comparison.long_detour_left_out else "No other route passes fewer reported areas. ")
            +
            f"{_name(lowest)} has the lowest reported exposure of those compared "
            f"({_areas(lowest.hotspots_passed)})."
        )
    if comparison.clear_id and comparison.clear_id != comparison.recommended_id:
        clear = routes[comparison.clear_id]
        codes.append("clear_route_available")
        parts.append(
            f"{_name(clear)} avoids every reported area it can, for {_more_minutes(clear.extra_duration_s)}; "
            "whether that is worth it is your choice."
        )
    if comparison.long_detour_left_out:
        codes.append("long_detour_left_out")
        parts.append("A route passing fewer reported areas takes much longer than the fastest, so it is not shown.")
    if origin_in_area:
        codes.append("origin_in_reported_area")
        parts.append("Your starting point is inside a reported area, so no route can avoid it.")
    if destination_in_area:
        codes.append("destination_in_reported_area")
        parts.append("Your destination is inside a reported area, so no route can avoid it.")
    if any_areas:
        parts.append(_EVIDENCE[evidence])
    if not street_network:
        codes.append("approximate_geometry")
        parts.append("The routing service could not be reached, so these paths are approximate lines.")
    elif walking_on_roads:
        codes.append("walking_follows_roads")

    per_route = {r.id: _route_reason(r, comparison) for r in comparison.routes}
    summary = " ".join(parts)
    if not check_wording(summary):  # defensive: templates above always pass
        summary = "Not enough data to compare these routes by lowest reported exposure."
    return codes, summary, per_route


MAX_ADVICE_CHARS = 600
# Sinhala and Tamil vowel signs are separate code points, so the same sentence
# is longer in characters; the limit is about reading length, not bytes.
MAX_ADVICE_CHARS_BY_LANGUAGE = {"si": 900, "ta": 900}
_ROUTE_REF = re.compile(r"\broute[- ](\d+)\b", re.IGNORECASE)
_AREA_COUNT = re.compile(r"\b(\d+)\s+reported\s+areas?\b", re.IGNORECASE)
_NUMBER = re.compile(r"\d+(?:\.\d+)?")

# What Agent 3 must change, per rejection code: the "required" field of the
# structured Integrity -> Route Risk message (proposal 5.2). English, because
# it is read by the agent, not shown to the traveller.
REQUIRED_FIX: dict[str, str] = {
    "empty_advice": "write one to three short sentences of advice",
    "too_long": f"keep the advice under {MAX_ADVICE_CHARS} characters",
    "unsafe_claim": "use 'lowest reported exposure' (in the viewer's language) and never claim a route is safe",
    "unknown_route": "name only the routes that were compared",
    "count_mismatch": "quote only reported-area counts from the tool output",
    "unsupported_number": "quote only numbers present in the tool output",
    "unknown_shown_as_low": "say 'not enough data' when no route passes a reported area",
    "recommendation_mismatch": "suggest only the route you picked; if none, say no route is suggested",
    "wrong_language": "write every sentence in the requested language, with no English sentences",
    "pick_not_allowed": "recommend only a route marked allowed: those passing the fewest reported areas",
    "unfaithful_claim": "state only what the tool output supports; do not add conditions, places or causes",
}

# The tool output fields the advice is drafted from and audited against.
AUDIT_FIELDS = {"route_id", "time_minutes", "distance_km", "exposure_count", "suggested", "lowest_exposure",
                "allowed"}
_SENTENCE = re.compile(r"(?<=[.!?])\s+")


_SCRIPTS = {"si": re.compile("[\u0d80-\u0dff]"), "ta": re.compile("[\u0b80-\u0bff]")}
_LATIN = re.compile("[A-Za-z]")
# Units and the odd name may stay in Latin letters; sentences may not.
MIN_OWN_SCRIPT_SHARE = 0.85


def in_viewers_language(advice: str, language: str) -> bool:
    """False when Sinhala or Tamil advice is partly written in English."""
    script = _SCRIPTS.get(language)
    if script is None:
        return True
    own, latin = len(script.findall(advice)), len(_LATIN.findall(advice))
    return own + latin == 0 or own / (own + latin) >= MIN_OWN_SCRIPT_SHARE


def label_route(route_id: str, language: str = "en") -> str:
    """'route-2' -> 'Route 2' / 'මාර්ගය 2' / 'வழி 2'."""
    return t("route_label", language).format(n=route_id.removeprefix("route-"))


def _route_refs(advice: str, language: str) -> list[str]:
    found = _ROUTE_REF.findall(advice)
    prefix = t("route_label", language).split("{n}")[0].strip()
    if language != "en" and prefix:
        found += re.findall(re.escape(prefix) + r"\s*(\d+)", advice)
    return found


def _number_forms(values: Iterable[float]) -> set[str]:
    forms: set[str] = set()
    for value in values:
        forms |= {f"{float(value):g}", f"{round(float(value), 1):g}", str(round(float(value))),
                  str(max(1, round(float(value))))}
    return forms


# EXTRA TIME LIMIT (removed for now): also took max_extra_minutes: float | None = None
def supported_numbers(route_tools: list[dict]) -> set[str]:
    """Every number a faithful draft could quote: ids, counts, times, differences."""
    values: list[float] = [len(route_tools)]
    times = [float(row["time_minutes"]) for row in route_tools if "time_minutes" in row]
    for row in route_tools:
        ident = str(row.get("route_id", "")).removeprefix("route-")
        if ident.isdigit():
            values.append(int(ident))
        values.append(int(row.get("exposure_count", 0)))
        if "distance_km" in row:
            values.append(float(row["distance_km"]))
    values += times
    values += [abs(a - b) for a in times for b in times]
    # EXTRA TIME LIMIT (removed for now):
    # if max_extra_minutes is not None:
        # values.append(max_extra_minutes)
    return _number_forms(values)


def follows_decision(advice: str, route_tools: list[dict], language: str = "en") -> bool:
    """True when the advice suggests nothing the route scorer did not.

    The approved "no route is suggested" phrase is set aside first. Any other
    sentence using a suggestion word (listed per language in the locale files)
    is allowed only when a route was suggested, and must then name it if it
    names any route. English words are checked in every language, because
    model drafts can mix languages.
    """
    suggested = next((str(r.get("route_id", "")).removeprefix("route-") for r in route_tools if r.get("suggested")),
                     None)
    terms = {term.strip().lower() for lang in {"en", language}
             for term in t("route_suggestion_terms", lang).split(",") if term.strip()}
    for sentence in _SENTENCE.split(advice):
        text = sentence.lower()
        for lang in {"en", language}:
            text = text.replace(t("route_no_suggestion", lang).lower(), "")
        if not any(term in text for term in terms):
            continue
        if suggested is None:
            return False
        named = _route_refs(sentence, language)
        if named and suggested not in named:
            return False
    return True


# EXTRA TIME LIMIT (removed for now): also took max_extra_minutes: float | None = None
def rules_pick(route_tools: list[dict]) -> str | None:
    """The rules' recommendation: the scorer's suggestion, else the quickest route."""
    if not route_tools:
        return None
    chosen = next((row for row in route_tools if row.get("suggested")), None) or min(
        route_tools, key=lambda row: (float(row.get("time_minutes", 0)), str(row.get("route_id", ""))))
    return str(chosen.get("route_id"))


def audit_route_pick(advice: str, route_tools: list[dict], pick: str | None,
                     language: str = "en") -> tuple[bool, str]:
    """The hard limit, then the wording audit against the route actually picked."""
    allowed = {str(row.get("route_id")) for row in route_tools if row.get("allowed")}
    if pick is not None:
        known = {str(row.get("route_id")) for row in route_tools}
        if pick not in (allowed or known):
            return False, "pick_not_allowed"
        route_tools = [{**row, "suggested": str(row.get("route_id")) == pick} for row in route_tools]
    return audit_route_advice(advice, route_tools, language)


def audit_route_advice(advice: str, route_tools: list[dict], language: str = "en") -> tuple[bool, str]:
    """Deterministic checks the Integrity agent applies to a Route Risk draft.

    Returns (passed, fixed reason code). Checks that the draft:
    * uses the approved phrase in the viewer's language and never claims safety;
    * is short enough to read on a phone;
    * names only routes that were actually compared;
    * suggests only the route the scorer suggested;
    * quotes only reported-area counts, and when the tool output carries
      times, only numbers that the tool output supports;
    * says "not enough data" when no route passes any reported area, so
      unknown is never presented as low.
    """
    if not advice or not advice.strip():
        return False, "empty_advice"
    if len(advice) > MAX_ADVICE_CHARS_BY_LANGUAGE.get(language, MAX_ADVICE_CHARS):
        return False, "too_long"
    if not check_wording(advice, language):
        return False, "unsafe_claim"
    if not in_viewers_language(advice, language):
        return False, "wrong_language"
    ids = {str(row.get("route_id", "")).removeprefix("route-") for row in route_tools}
    if any(match not in ids for match in _route_refs(advice, language)):
        return False, "unknown_route"
    if not follows_decision(advice, route_tools, language):
        return False, "recommendation_mismatch"
    counts = {int(row.get("exposure_count", 0)) for row in route_tools}
    if any(int(n) not in counts for n in _AREA_COUNT.findall(advice)):
        return False, "count_mismatch"
    if any("time_minutes" in row for row in route_tools):
        allowed = supported_numbers(route_tools)
        if any(f"{float(n):g}" not in allowed for n in _NUMBER.findall(advice)):
            return False, "unsupported_number"
    if route_tools and counts == {0} and t("not_enough_data", language).lower() not in advice.lower():
        return False, "unknown_shown_as_low"
    return True, "route_advice_consistent"


EvidenceQuality = Literal["insufficient", "limited", "sufficient"]


def assess_corridor(areas: list[dict]) -> tuple[EvidenceQuality, list[str]]:
    """Evidence quality of the reported areas near a journey (area report-count lookup tool).

    The Integrity agent applies it in parallel with routing (proposal 6.2).

    * no published area: insufficient. Absence of reports is not evidence;
    * areas formed by few or low-confidence reports: limited;
    * at least one area of 6+ reports at weight 0.6+: sufficient.
    Mirrors the evidence level shown with the comparison, so the app and the
    advice never disagree about how much the data can say.
    """
    if not areas:
        return "insufficient", ["no_reported_areas"]
    reasons: list[str] = []
    if any(not area.get("avoidable", True) for area in areas):
        reasons.append("unavoidable_area")
    if any(float(area.get("weight", 1.0)) < 0.6 for area in areas):
        reasons.append("low_confidence_reports")
    strong = any(int(area.get("report_count", 0)) >= 6 and float(area.get("weight", 1.0)) >= 0.6 for area in areas)
    return ("sufficient", ["repeated_reports", *reasons]) if strong else ("limited", ["few_reports", *reasons])


def template_advice(route_tools: list[dict], language: str = "en") -> str:
    """The fixed fallback built straight from tool output, in the viewer's language."""
    if not route_tools:
        return t("route_advice_no_routes", language)
    best = next((row for row in route_tools if row.get("lowest_exposure")), None) or min(
        route_tools, key=lambda row: (int(row.get("exposure_count", 0)), float(row.get("time_minutes", 0)),
                                      str(row.get("route_id", ""))))
    return t("route_advice_template", language).format(
        route_id=str(best.get("route_id", "")).removeprefix("route-"))


def _route_reason(route: ScoredRoute, comparison: Comparison) -> str:
    timing = "the fastest option" if route.extra_duration_s == 0 else f"{_minutes(route.extra_duration_s)} min longer"
    text = f"{_name(route)}: {timing}, passes {_areas(route.hotspots_passed)}"
    if route.id == comparison.recommended_id:
        text += "; suggested for lower reported exposure"
    elif route.id == comparison.lowest_exposure_id and len(comparison.routes) > 1:
        text += "; lowest reported exposure of these"
    elif route.id == comparison.clear_id:
        text += "; avoids every reported area it can"
    return text + "."
