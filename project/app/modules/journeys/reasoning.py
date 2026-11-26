"""Owner A: deterministic route reasoning built only from tool output.

This is the explanation shown immediately with every route comparison, and the
fixed template used when the Route Risk agent's draft does not pass audit.

Two outputs:
* ``reason_codes``: stable codes the app renders in the viewer's language;
* ``summary``: one English sentence (agents and the audit work in English).

Wording rule (ARCHITECTURE section 8.5): say "lowest reported exposure", never
the word "safe", and never present unknown as low. ``check_wording`` enforces
the same rule the orchestrator applies.
"""

import re
from typing import Literal

from app.modules.journeys.routing import Comparison, ScoredRoute
from app.shared.schemas.hotspots import EvidenceLevel

ReasonCode = Literal[
    "recommended_lower_exposure",  # a detour lowers reported exposure enough to suggest
    "fastest_already_clear",       # the quickest way passes no reported area
    "no_better_route",             # nothing lowered exposure enough for the extra time
    "clear_route_available",       # a longer route enters no reported area
    "no_reported_areas_nearby",    # not enough data near this journey
    "origin_in_reported_area",
    "destination_in_reported_area",
    "approximate_geometry",        # OSRM unreachable: lines, not directions
    "walking_follows_roads",       # no pedestrian profile on the routing service
]

_FORBIDDEN = re.compile(r"\bsafe(ly|r|st|ty)?\b", re.IGNORECASE)


def check_wording(text: str) -> bool:
    """True when advice uses the approved phrase and never claims safety."""
    return "lowest reported exposure" in text.lower() and _FORBIDDEN.search(text) is None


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
            "Within that extra time it has the lowest reported exposure of the options compared."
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
            "No route lowered reported exposure enough to be worth the extra time. "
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
_ROUTE_REF = re.compile(r"\broute[- ](\d+)\b", re.IGNORECASE)
_AREA_COUNT = re.compile(r"\b(\d+)\s+reported\s+areas?\b", re.IGNORECASE)


def audit_route_advice(advice: str, route_tools: list[dict]) -> tuple[bool, str]:
    """Deterministic checks the Integrity agent applies to a Route Risk draft.

    Returns (passed, fixed reason code). Checks that the draft:
    * uses "lowest reported exposure" and never claims safety;
    * is short enough to read on a phone;
    * names only routes that were actually compared;
    * quotes only reported-area counts that a compared route actually has;
    * says "not enough data" when no route passes any reported area, so
      unknown is never presented as low.
    """
    if not advice or not advice.strip():
        return False, "empty_advice"
    if len(advice) > MAX_ADVICE_CHARS:
        return False, "too_long"
    if not check_wording(advice):
        return False, "unsafe_claim"
    ids = {str(t.get("route_id", "")).removeprefix("route-") for t in route_tools}
    if any(match not in ids for match in _ROUTE_REF.findall(advice)):
        return False, "unknown_route"
    counts = {int(t.get("exposure_count", 0)) for t in route_tools}
    if any(int(n) not in counts for n in _AREA_COUNT.findall(advice)):
        return False, "count_mismatch"
    if route_tools and counts == {0} and "not enough data" not in advice.lower():
        return False, "unknown_shown_as_low"
    return True, "route_advice_consistent"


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
