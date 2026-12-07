"""Owner A: the Route Risk agent's own tools (proposal 5.1).

Deterministic code over the routing tool's output and the hotspot data behind
it. The agent chooses which to call and with what; it cannot call anything else,
change a result, or see coordinates, report text or anyone's identity.
"""

from app.agents.base import ToolRegistry
from app.modules.journeys.help_points import NEAR_ROUTE_M
from app.modules.journeys.reasoning import PROMPT_AREAS
from app.shared.schemas.case_record import RouteToolOutput

# What the agent is told about each tool, and the arguments it takes.
TOOL_GUIDE: dict[str, dict] = {
    "inspect_route": {
        "args": ["route_id"],
        "returns": "the reported areas along one route, most reports first: reports behind each, incident types, "
                   "safety concerns, when they mostly happened, the newest report's age and km inside",
    },
    "compare_routes": {
        "args": ["route_id", "other_route_id"],
        "returns": "what the first route gains and costs against the second: minutes, km inside reported areas, "
                   "and which areas are on both or only one",
    },
    "nearby_help": {
        "args": ["route_id"],
        "returns": "police stations along one route, from OpenStreetMap: how many are within reach, and the first "
                   "few passed with their name, metres from the route and km from the start",
    },
}


# The call that ends the agent's turn: its pick and what the traveller reads.
ANSWER = "recommend_route"
_ANSWER_ARGS = ["advice", "recommended_route_id"]


def _function(name: str, description: str, args: list[str]) -> dict:
    return {"name": name, "description": description, "parameters": {
        "type": "object", "properties": {arg: {"type": "string"} for arg in args}, "required": args,
        "additionalProperties": False}}


def model_functions(may_investigate: bool, may_answer: bool = True) -> list[dict]:
    """What the model may call: the tools while it has calls left, and the answer
    once it may give one."""
    tools = [_function(name, f"Returns {guide['returns']}.", guide["args"]) for name, guide in TOOL_GUIDE.items()]
    answer = _function(ANSWER, "Finish: give your recommended route and the advice shown to the traveller.",
                       _ANSWER_ARGS)
    return [*(tools if may_investigate else []), *([answer] if may_answer else [])]


class ToolError(ValueError):
    """A call the tools cannot answer. The message is safe to hand back to the agent."""


def route_tool_registry(routes: list[RouteToolOutput]) -> ToolRegistry:
    """The tools for one journey, bound to that journey's routes only."""
    by_id = {route.route_id: route for route in routes}

    def find(route_id: object) -> RouteToolOutput:
        if not isinstance(route_id, str) or route_id not in by_id:
            raise ToolError("unknown route_id")
        return by_id[route_id]

    def inspect_route(route_id: str) -> dict:
        route = find(route_id)
        return {"route_id": route.route_id, "areas": [area.model_dump() for area in route.areas[:PROMPT_AREAS]],
                "areas_not_listed": max(0, len(route.areas) - PROMPT_AREAS),
                "area_distance_km": route.area_distance_km}

    def compare_routes(route_id: str, other_route_id: str) -> dict:
        first, second = find(route_id), find(other_route_id)
        mine, theirs = {a.area for a in first.areas}, {a.area for a in second.areas}
        return {
            "route_id": first.route_id, "other_route_id": second.route_id,
            "minutes_more": round(first.time_minutes - second.time_minutes, 1),
            "km_more_inside_reported_areas": round(first.area_distance_km - second.area_distance_km, 1),
            "reports_more": first.reports_passed - second.reports_passed,
            "areas_on_both": sorted(mine & theirs), "areas_only_on_first": sorted(mine - theirs),
            "areas_only_on_other": sorted(theirs - mine),
        }

    def nearby_help(route_id: str) -> dict:
        route = find(route_id)
        return {
            "route_id": route.route_id, "within_metres": NEAR_ROUTE_M, "police_stations": route.police_nearby,
            "first_passed": [point.model_dump(exclude={"kind"}) for point in route.help_points],
            "about": "places to ask for help, mapped by volunteers; they say nothing about incidents on the "
                     "route, and a station that is not listed may be unmapped",
        }

    registry = ToolRegistry()
    registry.register("inspect_route", inspect_route)
    registry.register("compare_routes", compare_routes)
    registry.register("nearby_help", nearby_help)
    return registry


def run_tool(registry: ToolRegistry, name: object, args: object) -> tuple[str, dict]:
    """Run one requested call. Returns (a trace label, the result or an error)."""
    if not isinstance(name, str) or name not in TOOL_GUIDE or not isinstance(args, dict):
        return "refused", {"error": "unknown tool; use one listed in tools"}
    wanted = TOOL_GUIDE[name]["args"]
    values = [args.get(key) for key in wanted]
    try:
        result = registry.get(name)(*values)
    except ToolError as error:
        return f"{name}:refused", {"error": str(error)}
    # Only ids that were accepted reach the trace.
    return f"{name}:{','.join(str(v) for v in values)}", result  # type: ignore[return-value]
