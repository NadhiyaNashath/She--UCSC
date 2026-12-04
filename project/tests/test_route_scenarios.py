"""Owner A: what the committed route eval scenarios must cover (no network, no model)."""

import json
from pathlib import Path

from app.modules.journeys.reasoning import rules_pick

SCENARIOS = [json.loads(line) for line in
             (Path(__file__).parent / "eval" / "route_scenarios.jsonl").read_text(encoding="utf-8").splitlines()]


def test_at_least_half_the_scenarios_offer_a_choice_of_routes() -> None:
    several = [s for s in SCENARIOS if len(s["labels"]["allowed_route_ids"]) > 1]
    assert len(several) * 2 >= len(SCENARIOS)
    assert all(s["labels"]["model_invoked"] for s in several)


def test_evening_and_night_travel_are_covered() -> None:
    assert {"evening", "night"} <= {s["request"]["time_period"] for s in SCENARIOS}
    assert all(s["route_context"]["time_period"] == s["request"]["time_period"] for s in SCENARIOS)


def test_labels_follow_from_the_saved_tool_output() -> None:
    assert len({s["id"] for s in SCENARIOS}) == len(SCENARIOS)
    for s in SCENARIOS:
        tools, labels = s["route_tools"], s["labels"]
        assert labels["allowed_route_ids"] == [r["route_id"] for r in tools if r["allowed"]], s["id"]
        assert labels["min_allowed_exposure"] == min(r["exposure_count"] for r in tools if r["allowed"]), s["id"]
        assert labels["rules_pick"] == rules_pick(tools), s["id"]
