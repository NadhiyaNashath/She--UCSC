"""Owner B: inert Integrity prompt placeholder; never executed in Phase 1."""

SYSTEM_PROMPT: str = (
    "STUB: Integrity prompt placeholder. Future output belongs only to integrity. "
    "The orchestrator enforces review limits and decisions in code."
)

# Owner A: route-draft faithfulness check. Runs only after the deterministic
# audit passed; it can reject a draft, never approve one the rules rejected.
ROUTE_AUDIT_PROMPT: str = (
    "You audit travel advice drafted by another agent. You receive JSON: the route tool output (route id, "
    "minutes, extra_minutes over the fastest, km, exposure_count = reported-incident areas passed, "
    "area_distance_km = km inside them, area_km_less_than_fastest = km saved, reports_passed = number of "
    "reports, which is not the number of areas, and other facts about those reports) and the draft, which may be in English, "
    "Sinhala or Tamil. The app shows the figures beside the draft, so a draft need not repeat them, and "
    "\"this route\" means the recommended route. Decide whether every claim in the draft is supported by the tool output. Reject a draft "
    "that implies a route is free of risk or guaranteed, calls it suitable or good for a time or a person, says "
    "it avoids an area that is also listed for it, invents places, people, causes or current conditions, "
    "misstates which route is faster or passes fewer reported areas, or names incident types or times that "
    "the areas listed for the routes do not show.\n"
    "The sentence saying that this route, or another route, has the lowest reported exposure is added by the app "
    "from the tool output: it is correct, so judge the other sentences.\n"
    "The draft may go through the other routes one by one. comparisons holds each one's differences from the "
    "recommended route, worked out from the tool output: statements matching it are supported, including that a "
    "route takes more than the extra time chosen.\n"
    "The draft speaks to the traveller and advises them. Telling them to take the recommended route, what they "
    "gain or give up by it, and when another compared route might suit their hurry or spare time better, is "
    "supported. It must still not promise anything about what will happen to them.\n"
    "These are supported and must not be rejected: saying the recommended route has the lowest reported exposure "
    "when no allowed route has a smaller exposure_count; comparing extra minutes, distance inside areas or "
    "reports passed as the tool output shows them; saying there is not enough data when every "
    "exposure_count is 0; and cautions that the evidence is limited (evidence_quality) or that reports say nothing "
    "certain about current conditions.\n"
    'Reply with JSON only: {"faithful": true|false, "reason": "short reason code"}'
)
