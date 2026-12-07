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
from app.modules.journeys.help_points import NEAR_ROUTE_M
from app.modules.journeys.routing import Comparison, ScoredRoute
from app.shared.schemas.case_record import RouteToolOutput
from app.shared.schemas.hotspots import EvidenceLevel

ReasonCode = Literal[
    "recommended_lower_exposure",  # a detour lowers reported exposure enough to suggest
    "fastest_already_clear",       # the quickest way passes no reported area
    "no_better_route",             # no other route passes fewer reported areas
    "clear_route_available",       # a longer route enters no reported area
    "long_detour_left_out",        # a route passing fewer areas needs more extra time than chosen
    "no_reported_areas_nearby",    # not enough data near this journey
    "origin_in_reported_area",
    "destination_in_reported_area",
    "approximate_geometry",        # OSRM unreachable: lines, not directions
    "walking_follows_roads",       # no pedestrian profile on the routing service
]

# "Safe", and the words that say the same thing another way.
_FORBIDDEN = re.compile(r"\b(safe(ly|r|st|ty)?|secure(ly)?|suitable|ideal|good for)\b", re.IGNORECASE)


def _claim_terms(language: str) -> list[str]:
    return [term.strip() for term in t("safety_claim_terms", language).split(",") if term.strip()]


def check_wording(text: str, language: str = "en") -> bool:
    """True when advice uses the approved phrase and never claims safety, or that
    a route is fit for a time or a person.

    The English words are rejected in every language, because model drafts can
    mix languages. Sinhala and Tamil terms are word stems, matched as substrings.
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
    # A route entering no avoidable area, shown though it needs more extra time.
    longer_clear = comparison.clear_id is not None and comparison.clear_id != comparison.recommended_id

    if not any_areas:
        codes.append("no_reported_areas_nearby")
        parts.append(
            f"No reported areas are published near this journey, so {_name(fastest)}, "
            "the fastest, also has the lowest reported exposure by default."
        )
    elif comparison.recommended_id:
        best = routes[comparison.recommended_id]
        codes.append("recommended_lower_exposure")
        how = (f"it passes {_areas(best.avoidable_passed)} you could avoid, instead of "
               f"{fastest.avoidable_passed} on the fastest route"
               if best.avoidable_passed < fastest.avoidable_passed
               else "it keeps further from reported areas than the fastest route")
        parts.append(f"{_name(best)} is suggested: {how}, for {_more_minutes(best.extra_duration_s)}.")
        if not longer_clear:
            parts.append("Reported exposure comes first: it has the lowest reported exposure of the options compared.")
    elif comparison.fastest_clear:
        codes.append("fastest_already_clear")
        avoidable = "no reported area that a route could avoid" if (origin_in_area or destination_in_area) \
            else "no reported areas"
        if len(routes) == 1:
            parts.append(
                f"{_name(fastest)} is the only route to compare. It passes {avoidable}, "
                "so it has the lowest reported exposure."
            )
        else:
            parts.append(
                f"{_name(fastest)}, the fastest, passes {avoidable}, so it also has the lowest reported "
                "exposure and there is no reason to travel further."
            )
    else:
        lowest = routes.get(comparison.lowest_exposure_id or "", fastest)
        codes.append("no_better_route")
        if longer_clear:
            parts.append("No route within the chosen extra time passes fewer reported areas.")
        elif len(routes) == 1:
            parts.append(
                f"{_name(lowest)} is the only route to compare, so it has the lowest reported exposure "
                f"by default ({_areas(lowest.hotspots_passed)})."
            )
        else:
            parts.append(
                ("No route within the chosen extra time passes fewer reported areas. "
                 if comparison.hidden else "No other route passes fewer reported areas. ")
                +
                f"{_name(lowest)} has the lowest reported exposure of those compared "
                f"({_areas(lowest.hotspots_passed)})."
            )
    if longer_clear:
        clear = routes[comparison.clear_id]  # type: ignore[index]
        codes.append("clear_route_available")
        parts.append(
            f"{_name(clear)} has the lowest reported exposure: it avoids every reported area it can, for "
            f"{_more_minutes(clear.extra_duration_s)}, beyond the extra time chosen; whether that is worth it "
            "is your choice."
        )
    if comparison.hidden:
        codes.append("long_detour_left_out")
        parts.append(f"A route passing fewer reported areas takes {_more_minutes(comparison.hidden.extra_duration_s)}, "
                     "beyond the extra time chosen, so it is not shown.")
    if origin_in_area:
        codes.append("origin_in_reported_area")
        parts.append("Your starting point is inside a reported area, so no route can avoid it.")
    if destination_in_area:
        codes.append("destination_in_reported_area")
        parts.append("Your destination is inside a reported area, so no route can avoid it.")
    if any_areas and evidence in _EVIDENCE:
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


# Room for a reason and a sentence about each other route. The model is asked
# for less (see its prompt), so a slightly long reply is not thrown away.
MAX_ADVICE_CHARS = 900
# Sinhala and Tamil vowel signs are separate code points, so the same sentence
# is longer in characters; the limit is about reading length, not bytes.
MAX_ADVICE_CHARS_BY_LANGUAGE = {"si": 1300, "ta": 1300}
# The agent's names for areas ("area-4") mean nothing to a traveller.
_AREA_LABEL = re.compile(r"\barea-\d+", re.IGNORECASE)
_ROUTE_REF = re.compile(r"\broute[- ](\d+)\b", re.IGNORECASE)
_AREA_COUNT = re.compile(r"\b(\d+)\s+reported\s+areas?\b", re.IGNORECASE)
_NUMBER = re.compile(r"\d+(?:\.\d+)?")
_POLICE_COUNT = re.compile(r"\b(\d+)\s+police\s+stations?\b", re.IGNORECASE)
# How each language names the police. Sinhala and Tamil need fluent review.
_POLICE = {"en": re.compile(r"\bpolice\b", re.IGNORECASE), "si": re.compile("පොලිස"), "ta": re.compile("காவல்")}

# What Agent 3 must change, per rejection code: the "required" field of the
# structured Integrity -> Route Risk message (proposal 5.2). English, because
# it is read by the agent, not shown to the traveller.
REQUIRED_FIX: dict[str, str] = {
    "empty_advice": "write the advice",
    "too_long": f"keep the advice under {MAX_ADVICE_CHARS} characters",
    "unsafe_claim": "never call a route safe, secure, suitable or good for a time or a person; never use safe, "
                    "safely, safer, safest, safety, secure, suitable, ideal or good for, even in a negative sentence",
    "unknown_route": "name only the routes that were compared",
    "internal_label": "never write area labels such as area-1; describe what was reported there",
    "count_mismatch": "quote only reported-area counts from the tool output",
    "unsupported_number": "quote only numbers present in the tool output",
    "recommendation_mismatch": "suggest only the route you picked; if none, say no route is suggested",
    "wrong_language": "write every sentence in the requested language, with no English sentences",
    "pick_not_allowed": "recommend only a route marked allowed: those passing the fewest reported areas",
    "unfaithful_claim": "state only what the tool output supports; do not add conditions, places or causes",
    "audit_unavailable": "state only what the tool output supports",
    "wrong_claim": "take extra minutes from extra_minutes and any distance saved from area_km_less_than_fastest, "
                   "and never say your route avoids reported areas it passes",
}

# The tool output fields the advice is drafted from and audited against.
AUDIT_FIELDS = {"route_id", "time_minutes", "distance_km", "exposure_count", "suggested", "lowest_exposure",
                "allowed", "beyond_extra_time", "extra_minutes", "area_distance_km", "area_km_less_than_fastest",
                "reports_passed",
                "newest_report_days_ago",
                "report_peak_times", "incident_categories", "safety_concerns", "areas",
                "police_nearby", "help_points"}
# A long route can pass many areas; a prompt carries only those with the most reports.
PROMPT_AREAS = 8


def prompt_row(route: RouteToolOutput) -> dict:
    """What a model reads about one route."""
    row = route.model_dump(include=AUDIT_FIELDS)
    row["areas"] = row["areas"][:PROMPT_AREAS]
    return row

_REPORT_FACTS = ("incident_categories", "safety_concerns", "report_peak_times")


def comparisons(rows: list[dict], pick: str, language: str = "en") -> dict:
    """The picked route's facts and how each other route differs from it.

    Worked out here so a model explaining the pick never has to subtract, or say
    which of two routes is the longer one.
    """
    mine = next(row for row in rows if row["route_id"] == pick)

    def facts(row: dict) -> dict:
        return {"reported_areas_passed": row["exposure_count"], **{key: row.get(key, []) for key in _REPORT_FACTS}}

    def versus(value: float, unit: str, more: str, less: str) -> str:
        return f"{abs(value):g} {unit} {more if value > 0 else less}" if value else "about the same"

    return {
        "if_you_recommend": pick,
        "this_route": {"time_minutes": round(mine["time_minutes"]),
                       "km_inside_reported_areas": mine.get("area_distance_km", 0), **facts(mine)},
        "other_routes": [{
            "route": label_route(row["route_id"], language),
            "time_against_this_route": versus(round(row["time_minutes"] - mine["time_minutes"]),
                                              "min", "longer", "shorter"),
            "km_inside_reported_areas_against_this_route": versus(
                round(row.get("area_distance_km", 0) - mine.get("area_distance_km", 0), 1), "km", "more", "less"),
            "needs_more_than_the_extra_time": row.get("beyond_extra_time", False), **facts(row),
        } for row in rows if row["route_id"] != pick],
    }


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


# A letter or vowel sign right after the phrase means it is part of a longer word.
_WORD_GOES_ON = {"si": "(?![\u0d80-\u0dff])", "ta": "(?![\u0b80-\u0bff])"}


def name_route(advice: str, route_id: str, language: str = "en") -> str:
    """The advice with "this route" replaced by the route's own name.

    It is read beside whichever route the traveller is looking at, where "this
    route" would seem to mean that one. An inflected form is left as it is.
    """
    phrase = re.escape(t("route_this", language)) + _WORD_GOES_ON.get(language, r"\b")
    return re.sub(phrase, label_route(route_id, language), advice, flags=re.IGNORECASE)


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


def supported_numbers(route_tools: list[dict]) -> set[str]:
    """Every number a faithful draft could quote: ids, counts, times, distances, differences."""
    values: list[float] = [len(route_tools)]
    for row in route_tools:
        ident = str(row.get("route_id", "")).removeprefix("route-")
        if ident.isdigit():
            values.append(int(ident))
        values.append(int(row.get("exposure_count", 0)))
        for key in ("distance_km", "extra_minutes", "reports_passed", "newest_report_days_ago"):
            if row.get(key) is not None:
                values.append(float(row[key]))
        values.append(abs(float(row.get("area_km_less_than_fastest") or 0)))
    # Police stations near a route, as the nearby_help tool states them.
    values.append(NEAR_ROUTE_M)
    for row in route_tools:
        values.append(int(row.get("police_nearby", 0)))
        for point in row.get("help_points") or []:
            values += [float(point.get("metres_from_route", 0)), float(point.get("km_from_start", 0))]
    # Quantities worth comparing between routes, and their differences.
    for key in ("time_minutes", "area_distance_km", "reports_passed"):
        found = [float(row[key]) for row in route_tools if row.get(key) is not None]
        values += found
        values += [abs(a - b) for a in found for b in found]
    return _number_forms(values)


_NUM = r"(\d+(?:\.\d+)?)"
_KM = r"\s*(?:km|kilomet(?:re|er)s?)"
_MINUTE_CLAIMS = [re.compile(p, re.IGNORECASE) for p in (
    _NUM + r"\s*(?:extra|more|additional)\s+min",
    _NUM + r"\s*min(?:ute)?s?\s+(?:longer|more|extra|slower)",
    r"\badds\s+" + _NUM + r"\s*min",
)]
_DISTANCE_CLAIMS = [re.compile(p, re.IGNORECASE) for p in (
    _NUM + _KM + r"\s+(?:less|fewer|shorter)",
    r"\b(?:saves?|saving|cuts?|cutting|reduces?|reducing)\b[^.;]*?\bby\s+" + _NUM + _KM,
    r"\b(?:saves?|saving|cuts?|cutting)\s+" + _NUM + _KM,
)]
_CLAIMS_CLEAR = re.compile(
    r"\b(?:avoids (?:all|every|any)(?: of the)? reported|passes (?:no|zero) reported|no reported areas)",
    re.IGNORECASE)


def english_claims_hold(advice: str, route_tools: list[dict], pick: str) -> bool:
    """False when English advice misstates the picked route.

    A number being somewhere in the tool output is not enough: extra minutes and
    distance saved must be the picked route's own, and it cannot be said to
    avoid areas it passes.
    """
    row = next((r for r in route_tools if str(r.get("route_id")) == pick), None)
    if row is None:
        return True

    def gaps(key: str) -> list[float]:
        mine = float(row.get(key) or 0)
        return [abs(mine - float(other[key])) for other in route_tools if other.get(key) is not None]

    minutes = [float(row.get("extra_minutes") or 0), *gaps("time_minutes")]
    kilometres = [abs(float(row.get("area_km_less_than_fastest") or 0)),
                  *gaps("area_distance_km"), *gaps("distance_km")]
    claims = (
        # Whole minutes are fair rounding; 2.4 km saved is not "2 km".
        (_MINUTE_CLAIMS, _number_forms(minutes)),
        (_DISTANCE_CLAIMS, {f"{round(value, 1):g}" for value in kilometres}),
    )
    for patterns, accepted in claims:
        for pattern in patterns:
            if any(f"{float(found):g}" not in accepted for found in pattern.findall(advice)):
                return False
    if int(row.get("exposure_count") or 0):
        number = pick.removeprefix("route-")
        for sentence in _SENTENCE.split(advice):
            named = _ROUTE_REF.findall(sentence)
            # A sentence about another route may well say that one avoids them.
            if _CLAIMS_CLEAR.search(sentence) and (not named or number in named):
                return False
    return True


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


def rules_pick(route_tools: list[dict]) -> str | None:
    """The rules' recommendation: the scorer's suggestion, else the quickest allowed route."""
    if not route_tools:
        return None
    chosen = next((row for row in route_tools if row.get("suggested")), None) or min(
        [row for row in route_tools if row.get("allowed")] or route_tools,
        key=lambda row: (float(row.get("time_minutes", 0)), str(row.get("route_id", ""))))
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
    passed, reason = audit_route_advice(advice, route_tools, language)
    if passed and pick is not None and language == "en" and not english_claims_hold(advice, route_tools, pick):
        return False, "wrong_claim"
    return passed, reason


def police_claims_hold(advice: str, route_tools: list[dict], language: str = "en") -> bool:
    """Police are mentioned only when a route has a station near it, and counted as the tool did."""
    pattern = _POLICE.get(language, _POLICE["en"])
    if not (pattern.search(advice) or _POLICE["en"].search(advice)):
        return True
    counts = {int(row.get("police_nearby", 0)) for row in route_tools}
    if not any(counts):
        return False
    return all(int(n) in counts for n in _POLICE_COUNT.findall(advice))


def audit_route_advice(advice: str, route_tools: list[dict], language: str = "en") -> tuple[bool, str]:
    """Deterministic checks the Integrity agent applies to a Route Risk draft.

    Returns (passed, fixed reason code). Checks that the draft:
    * uses the approved phrase in the viewer's language and never claims safety;
    * is short enough to read on a phone;
    * names only routes that were actually compared;
    * suggests only the route the scorer suggested;
    * quotes only reported-area counts, and when the tool output carries
      times, only numbers that the tool output supports;
    * mentions police only when a route has a station near it, with its count.

    "Not enough data" is not required: a route with no reports is labelled on its
    card.
    """
    if not advice or not advice.strip():
        return False, "empty_advice"
    if len(advice) > MAX_ADVICE_CHARS_BY_LANGUAGE.get(language, MAX_ADVICE_CHARS):
        return False, "too_long"
    if not check_wording(advice, language):
        return False, "unsafe_claim"
    if not in_viewers_language(advice, language):
        return False, "wrong_language"
    if _AREA_LABEL.search(advice):
        return False, "internal_label"
    ids = {str(row.get("route_id", "")).removeprefix("route-") for row in route_tools}
    if any(match not in ids for match in _route_refs(advice, language)):
        return False, "unknown_route"
    if not follows_decision(advice, route_tools, language):
        return False, "recommendation_mismatch"
    counts = {int(row.get("exposure_count", 0)) for row in route_tools}
    if any(int(n) not in counts for n in _AREA_COUNT.findall(advice)):
        return False, "count_mismatch"
    if not police_claims_hold(advice, route_tools, language):
        return False, "unfaithful_claim"
    if any("time_minutes" in row for row in route_tools):
        allowed = supported_numbers(route_tools)
        if any(f"{float(n):g}" not in allowed for n in _NUMBER.findall(advice)):
            return False, "unsupported_number"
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
