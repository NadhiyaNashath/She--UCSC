"""Owner B: inert Integrity prompt placeholder; never executed in Phase 1."""

SYSTEM_PROMPT: str = (
    "STUB: Integrity prompt placeholder. Future output belongs only to integrity. "
    "The orchestrator enforces review limits and decisions in code."
)

# Owner A: route-draft faithfulness check. Runs only after the deterministic
# audit passed; it can reject a draft, never approve one the rules rejected.
ROUTE_AUDIT_PROMPT: str = (
    "You audit travel advice drafted by another agent. You receive JSON: the route tool output (route id, "
    "minutes, km, exposure_count = reported-incident areas passed) and the draft, which may be in English, "
    "Sinhala or Tamil. Decide whether every claim in the draft is supported by the tool output. Reject a draft "
    "that implies a route is free of risk or guaranteed, invents places, people, causes or current conditions, "
    "misstates which route is faster or passes fewer reported areas, or hides that reports reflect reporting.\n"
    'Reply with JSON only: {"faithful": true|false, "reason": "short reason code"}'
)
