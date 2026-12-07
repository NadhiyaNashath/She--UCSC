"""Owner A: journey planner, Route Risk + Integrity route graph, live journey and sharing."""

import asyncio
import json
import re
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from uuid import UUID

import httpx
import pytest
from fastapi.testclient import TestClient

from app.agents.integrity.agent import IntegrityAgent
from app.agents.orchestrator.graphs import build_route_graph
from app.agents.orchestrator.rules import valid_route_wording
from app.agents.route_risk.agent import RouteRiskAgent, draft_advice
from app.core.auth import CurrentUser, get_current_user
from app.core.i18n import load_locale
from app.modules.journeys import places, routing, tracking_page
from app.modules.journeys.cleanup import journey_purge_loop
from app.modules.journeys.config import get_journey_settings
from app.modules.journeys.reasoning import audit_route_advice, check_wording, explain
from app.modules.journeys.store import (
    AdviceRecord, JourneyRecord, MemoryJourneyStore, ShareRecord, memory_store,
)
from app.shared.schemas.case_record import CaseRecord, RouteToolOutput
from app.shared.schemas.common import Coordinates
from app.shared.schemas.hotspots import HotspotArea
from main import create_app

TRAVELLER = {"X-Dev-Role": "traveller"}
ORIGIN, DESTINATION = (6.8800, 79.8500), (6.9400, 79.8500)


def area(lat: float, lng: float, *, radius: float = 500, weight: float = 1.0, intensity: float = 1.0,
         id: str = "hotspot-1") -> HotspotArea:
    return HotspotArea(id=id, center=Coordinates(lat=lat, lng=lng), radius_m=radius, report_count=5,
                       intensity=intensity, weight=weight, incident_categories=["UNWANTED_FOLLOWING"])


def line(*points: tuple[float, float], steps: int = 20) -> list[tuple[float, float]]:
    out = [points[0]]
    for a, b in zip(points, points[1:], strict=False):
        out += [(a[0] + (b[0] - a[0]) * i / steps, a[1] + (b[1] - a[1]) * i / steps) for i in range(1, steps + 1)]
    return out


DIRECT = line(ORIGIN, DESTINATION)
DETOUR = line(ORIGIN, (6.9100, 79.8600), DESTINATION)          # ~1.1 km east; ~4 min longer
LONG_DETOUR = line(ORIGIN, (6.9100, 79.8800), DESTINATION)     # ~3.3 km east; ~33 min longer
VERY_LONG_DETOUR = line(ORIGIN, (6.9100, 79.9100), DESTINATION)  # over twice as long
MIDDLE_AREA = area(6.9100, 79.8500)


def tools(*rows: tuple[str, float, int]) -> list[RouteToolOutput]:
    return [RouteToolOutput(country="lk", region="lk", route_id=r, time_minutes=t, distance_km=1, exposure_count=e)
            for r, t, e in rows]


# --- deterministic tools --------------------------------------------------------------------------

def test_exposure_is_relative_and_confidence_weighted() -> None:
    confident, _ = routing.score_route(DIRECT, [MIDDLE_AREA])
    unsure, _ = routing.score_route(DIRECT, [area(6.91, 79.85, weight=0.3)])
    clear, passed = routing.score_route(LONG_DETOUR, [MIDDLE_AREA])
    assert 0 < unsure < confident <= 100
    assert clear < 5 and passed == []


def test_no_recommendation_when_fastest_already_avoids_everything() -> None:
    far = area(7.5, 80.5)
    result = routing.compare_routes([(DIRECT, 0), (DETOUR, 0)], [far], "walk")
    assert result.recommended_id is None and result.clear_id is None
    assert result.lowest_exposure_id == "route-1"


def test_a_route_passing_fewer_reported_areas_is_recommended() -> None:
    result = routing.compare_routes([(DIRECT, 0), (DETOUR, 0)], [MIDDLE_AREA], "walk")
    assert result.recommended_id == "route-2" and result.allowed_ids == ("route-2",)
    roles = {r.id: r.role for r in result.routes}
    assert roles == {"route-1": "fastest", "route-2": "avoids-all"}


def test_a_route_beyond_the_extra_time_is_hidden_and_offered_as_a_choice() -> None:
    result = routing.compare_routes([(DIRECT, 0), (VERY_LONG_DETOUR, 0)], [MIDDLE_AREA], "walk")
    assert [r.id for r in result.routes] == ["route-1"] and result.allowed_ids == ("route-1",)
    assert result.recommended_id is None and result.clear_id is None
    # More than half as long again, so only the choice of extra time shows it.
    assert result.hidden.extra_duration_s > 80 * 60 and result.hidden.extra_time == "any"
    codes, summary, _ = explain(result, evidence="limited", any_areas=True, origin_in_area=False,
                                destination_in_area=False, street_network=True, walking_on_roads=True)
    assert "long_detour_left_out" in codes and "beyond the extra time chosen" in summary
    chosen = routing.compare_routes([(DIRECT, 0), (VERY_LONG_DETOUR, 0)], [MIDDLE_AREA], "walk", extra_time="any")
    assert chosen.recommended_id == "route-2" and chosen.hidden is None


def test_a_longer_route_avoiding_every_area_is_shown_but_not_recommended() -> None:
    # About 34 minutes longer: past the extra time, within half as long again.
    result = routing.compare_routes([(DIRECT, 0), (LONG_DETOUR, 0)], [MIDDLE_AREA], "walk")
    assert [r.id for r in result.routes] == ["route-1", "route-2"] and result.hidden is None
    assert result.allowed_ids == ("route-1",) and result.recommended_id is None
    assert result.clear_id == result.lowest_exposure_id == "route-2"
    assert result.routes[1].role == "avoids-all" and result.routes[1].hotspots_passed == 0
    assert [r.beyond_extra_time for r in result.routes] == [False, True]
    codes, summary, _ = explain(result, evidence="limited", any_areas=True, origin_in_area=False,
                                destination_in_area=False, street_network=True, walking_on_roads=True)
    assert "clear_route_available" in codes and "beyond the extra time chosen" in summary
    assert "No other route passes fewer" not in summary and check_wording(summary)
    chosen = routing.compare_routes([(DIRECT, 0), (LONG_DETOUR, 0)], [MIDDLE_AREA], "walk", extra_time="any")
    assert chosen.recommended_id == "route-2" and chosen.clear_id == "route-2"


def test_the_longer_clear_route_takes_a_place_among_the_choices() -> None:
    # Others pass the same area as the quickest: one makes way for the clear one.
    near = [(line(ORIGIN, (6.9100, 79.8500 + 0.001 * i), DESTINATION), 0) for i in range(1, 5)]
    result = routing.compare_routes([(DIRECT, 0), *near, (LONG_DETOUR, 0)], [MIDDLE_AREA], "walk")
    assert len(result.routes) <= routing.MAX_ROUTES and result.clear_id is not None
    clear = next(r for r in result.routes if r.id == result.clear_id)
    assert clear.hotspots_passed == 0 and clear.id not in result.allowed_ids


@pytest.mark.parametrize("mode,fastest_min,default_min,more_min", [
    ("walk", 10, 5, 10), ("walk", 30, 9, 18), ("walk", 204, 15, 30),
    ("drive", 10, 5, 10), ("drive", 30, 9, 18), ("drive", 90, 10, 20),
])
def test_extra_time_is_a_share_of_the_trip_within_limits(mode, fastest_min, default_min, more_min) -> None:
    assert routing.extra_limit_s("default", mode, fastest_min * 60) == default_min * 60
    assert routing.extra_limit_s("more", mode, fastest_min * 60) == more_min * 60
    assert routing.extra_limit_s("any", mode, fastest_min * 60) is None


def test_a_longer_route_that_avoids_nothing_more_is_only_a_choice() -> None:
    # Both cross the area; the second is much longer. Close ones may be chosen.
    wide = area(6.9100, 79.8500, radius=4000)
    far = routing.compare_routes([(DIRECT, 0), (LONG_DETOUR, 0)], [wide], "walk", extra_time="any")
    assert [r.id for r in far.routes] == ["route-1", "route-2"] and far.hidden is None
    assert far.allowed_ids == ("route-1",) and far.recommended_id is None
    close = routing.compare_routes([(DIRECT, 0), (DETOUR, 0)], [wide], "walk")
    assert len(close.routes) == 2 and close.recommended_id is None  # the quickest is the rules' choice
    assert close.allowed_ids == ("route-1", "route-2")  # the agent may weigh them
    assert close.routes[1].inside_m > 0 and close.routes[1].reports_passed == wide.report_count


def test_a_drive_much_longer_in_distance_needs_any() -> None:
    # Quick in time, but far longer in kilometres: a bypass.
    candidates = [(DIRECT, 600), (line(ORIGIN, (6.9100, 79.9000), DESTINATION), 780)]
    limited = routing.compare_routes(candidates, [MIDDLE_AREA], "drive")
    assert len(limited.routes) == 1 and limited.hidden.extra_time == "any"
    assert len(routing.compare_routes(candidates, [MIDDLE_AREA], "drive", extra_time="any").routes) == 2


def test_at_most_four_routes_keeping_the_fastest_and_the_clearest() -> None:
    near = [(line(ORIGIN, (6.9100, 79.8500 + 0.001 * i), DESTINATION), 0) for i in range(5)]
    result = routing.compare_routes([(DIRECT, 0), *near, (DETOUR, 0)], [MIDDLE_AREA], "walk")
    assert len(result.routes) == routing.MAX_ROUTES
    assert any(r.role == "fastest" for r in result.routes) and min(r.avoidable_passed for r in result.routes) == 0


def test_a_longer_route_running_far_less_near_reports_is_offered_to_the_agent() -> None:
    # Both enter the same area, but the longer one only clips its edge.
    side = area(6.9100, 79.8300, radius=4000)
    result = routing.compare_routes([(DIRECT, 0), (LONG_DETOUR, 0)], [side], "walk", extra_time="any")
    quick, longer = result.routes
    assert quick.avoidable_passed == longer.avoidable_passed == 1 and longer.inside_m < quick.inside_m * 2 / 3
    assert result.allowed_ids == ("route-1", "route-2") and result.recommended_id is None
    assert [a.label for a in longer.areas] == ["area-1"] and longer.areas[0].inside_m == longer.inside_m


def test_slower_routes_are_shown_for_choice_but_never_chosen() -> None:
    # An hour's drive: 8 minutes more is past the close alternatives, but there to choose.
    result = routing.compare_routes([(DIRECT, 3600), (DETOUR, 4080), (DETOUR, 4170), (DETOUR, 4200)], [], "drive")
    assert [r.duration_s for r in result.routes] == [3600, 4080, 4170]
    assert result.allowed_ids == ("route-1",)  # nothing to weigh: the quickest


def test_a_route_more_than_half_as_long_again_is_not_added_for_choice() -> None:
    result = routing.compare_routes([(DIRECT, 3600), (DETOUR, 5400), (DETOUR, 5460)], [], "drive")
    assert [r.duration_s for r in result.routes] == [3600, 5400]


def test_choices_stop_at_three_with_the_fewest_reported_areas_first() -> None:
    both = area(6.9100, 79.8550, radius=1500)
    assert all(routing.score_route(g, [both])[1] for g in (DIRECT, DETOUR))
    times = [(DIRECT, 3600), (DETOUR, 4400), (DETOUR, 4100), (DETOUR, 4600)]
    result = routing.compare_routes(times, [both], "drive")
    assert [r.duration_s for r in result.routes] == [3600, 4400, 4100]
    assert len(result.routes) == routing.SHOWN_CHOICES and result.allowed_ids == ("route-1",)


def test_a_drive_far_longer_in_distance_is_not_added_for_choice() -> None:
    bypass = line(ORIGIN, (6.9100, 79.9000), DESTINATION)
    result = routing.compare_routes([(DIRECT, 600), (bypass, 1000)], [], "drive")
    assert [r.duration_s for r in result.routes] == [600]


def test_routes_sharing_their_path_are_one_route() -> None:
    assert not routing._is_distinct(list(DIRECT), [(DIRECT, 0)])
    # Nearly the same length, different streets: both are worth having.
    mirrored = line(ORIGIN, (6.9100, 79.8400), DESTINATION)
    assert routing._is_distinct(mirrored, [(DETOUR, 0)])


def test_with_nothing_reported_only_the_fastest_is_allowed() -> None:
    result = routing.compare_routes([(DETOUR, 0), (DIRECT, 0)], [], "walk")
    assert result.allowed_ids == ("route-2",) and result.recommended_id is None


def test_endpoint_areas_are_unavoidable_and_detected() -> None:
    at_start = area(*ORIGIN, id="start-area")
    assert routing.areas_containing(ORIGIN, [at_start, MIDDLE_AREA]) == [at_start]


def test_an_area_around_the_start_cannot_drive_the_choice() -> None:
    # Every route crosses the start area, so it must not make a longer route look
    # better, nor make the fastest route look like it needs avoiding.
    at_start = area(*ORIGIN, id="start-area", radius=900)
    result = routing.compare_routes([(DIRECT, 0), (LONG_DETOUR, 0)], [at_start], "walk", avoidable=[])
    assert result.fastest_clear and result.recommended_id is None and result.clear_id is None
    assert result.lowest_exposure_id == "route-1"
    assert all(r.hotspots_passed == 1 for r in result.routes)  # still displayed honestly
    _, summary, per_route = explain(result, evidence="limited", any_areas=True, origin_in_area=True,
                                    destination_in_area=False, street_network=True, walking_on_roads=True)
    assert "no reported area that a route could avoid" in summary and "more minute" not in summary
    assert "enters no reported area" not in per_route["route-1"]


def test_avoidance_waypoints_step_sideways_off_the_road() -> None:
    [waypoint] = routing.avoidance_waypoints(DIRECT, [MIDDLE_AREA], clearance=1.2, side=1)
    # The road runs north; the waypoint moves east/west, not along it.
    assert abs(waypoint[0] - MIDDLE_AREA.center.lat) < 0.001
    assert routing.haversine_m(waypoint, (MIDDLE_AREA.center.lat, MIDDLE_AREA.center.lng)) > MIDDLE_AREA.radius_m


def test_waypoints_arc_round_one_side_in_travel_order() -> None:
    points = routing.avoidance_waypoints(DIRECT, [MIDDLE_AREA], clearance=1.8, side=1, angles=(135, 90, 45))
    centre = (MIDDLE_AREA.center.lat, MIDDLE_AREA.center.lng)
    assert [p[0] for p in points] == sorted(p[0] for p in points)  # northwards, as travelled
    assert points[0][0] < centre[0] < points[2][0]
    assert all(routing.haversine_m(p, centre) > MIDDLE_AREA.radius_m for p in points)
    assert len({p[1] > centre[1] for p in points}) == 1  # all on the same side


def test_a_path_that_goes_up_a_side_road_and_back_is_noticed() -> None:
    spur = [ORIGIN, (6.9000, 79.8500), (6.9000, 79.8550), (6.9000, 79.8500), DESTINATION]
    assert routing._retraced_m(spur) > routing.MAX_RETRACED_M
    assert routing._retraced_m(DIRECT) == 0


def test_a_short_bypass_is_kept_though_it_shares_most_of_its_streets() -> None:
    south, north = (6.8400, 79.8500), (6.9800, 79.8500)
    road = line(south, north)
    # Leaves the long road only where it crosses the area.
    bypass = line(south, (6.9040, 79.8500), (6.9040, 79.8556), (6.9160, 79.8556), (6.9160, 79.8500), north)
    assert not routing._is_distinct(bypass, [(road, 0)])
    kept = routing.add_detours([(road, 0)], [(bypass, 0)], [MIDDLE_AREA], "walk")
    assert [g for g, _ in kept] == [road, bypass]


def test_a_detour_that_gains_nothing_is_left_out() -> None:
    wider = line(ORIGIN, (6.9100, 79.8503), DESTINATION)  # the same street, a little longer
    assert routing.add_detours([(DIRECT, 0)], [(wider, 0)], [MIDDLE_AREA], "walk") == [(DIRECT, 0)]


def test_driving_uses_osrm_time_walking_derives_from_distance() -> None:
    walk = routing.compare_routes([(DIRECT, 120.0)], [], "walk").routes[0]
    drive = routing.compare_routes([(DIRECT, 120.0)], [], "drive").routes[0]
    assert drive.duration_s == 120
    assert walk.duration_s == int(routing.path_length_m(DIRECT) / routing.WALKING_SPEED_MPS)


@pytest.mark.parametrize("candidates,areas", [
    ([(DIRECT, 0), (DETOUR, 0)], [MIDDLE_AREA]),
    ([(DIRECT, 0), (LONG_DETOUR, 0)], [MIDDLE_AREA]),
    ([(DIRECT, 0)], []),
    ([(DIRECT, 0), (DETOUR, 0)], [area(7.5, 80.5)]),
])
def test_reasoning_never_claims_safety(candidates, areas) -> None:
    comparison = routing.compare_routes(candidates, areas, "walk")
    codes, summary, per_route = explain(comparison, evidence="limited", any_areas=bool(areas),
                                        origin_in_area=False, destination_in_area=False,
                                        street_network=True, walking_on_roads=True)
    assert check_wording(summary) and valid_route_wording(summary)
    assert all(not re.search(r"\bsafe", text, re.I) for text in per_route.values())
    assert codes


@pytest.mark.parametrize("advice,reason", [
    ("Route 1 is safe.", "unsafe_claim"),
    ("Route 9 has the lowest reported exposure.", "unknown_route"),
    ("Route 2 has the lowest reported exposure (4 reported areas).", "count_mismatch"),
    ("", "empty_advice"),
    ("x lowest reported exposure " * 40, "too_long"),
])
def test_audit_rejects_bad_drafts(advice: str, reason: str) -> None:
    rows = [{"route_id": "route-1", "exposure_count": 2}, {"route_id": "route-2", "exposure_count": 0}]
    assert audit_route_advice(advice, rows) == (False, reason)


def test_advice_need_not_repeat_that_there_is_not_enough_data() -> None:
    # The app says it once, above the advice, when nothing was reported.
    rows = [{"route_id": "route-1", "exposure_count": 0}]
    assert audit_route_advice("Route 1 has the lowest reported exposure.", rows)[0]


@pytest.mark.parametrize("rows", [
    (("route-1", 10, 0), ("route-2", 12, 0)),
    (("route-1", 10, 1), ("route-2", 12, 2)),
    (("route-1", 10, 3), ("route-2", 13, 0)),
    (("route-1", 10, 3), ("route-2", 40, 0)),
])
def test_deterministic_draft_always_passes_its_audit(rows) -> None:
    advice, recommended = draft_advice(tools(*rows))
    assert audit_route_advice(advice, [t.model_dump() for t in tools(*rows)]) == (True, "route_advice_consistent")
    assert recommended is None  # only the route scorer suggests a route


class FakeLLM:
    def __init__(self, reply: str) -> None:
        self.reply, self.prompts = reply, []

    def complete(self, prompt: str, functions: list[dict] | None = None) -> str:
        self.prompts.append(prompt)
        return self.reply


def test_model_draft_used_only_when_it_passes() -> None:
    rows = [r.model_copy(update={"allowed": r.route_id == "route-2"})
            for r in tools(("route-1", 10, 3), ("route-2", 13, 0))]
    case = CaseRecord(id="c1", country="lk", region="lk", route_tools=rows)
    good = "Route 2 keeps away from the reports, for 3 more minutes."
    picked = {"advice": good, "recommended_route_id": "route-2"}
    output = RouteRiskAgent(FakeLLM(json.dumps(picked))).run(case).content
    stated = f"{good}\nThis route has the lowest reported exposure."
    assert (output.advice, output.recommended_route_id, output.by_model) == (stated, "route-2", True)
    # An unsafe draft goes to Integrity, which rejects it; it is never published.
    unsafe = build_route_graph(RouteRiskAgent(FakeLLM(json.dumps({**picked, "advice": "Route 2 is safe."}))),
                               IntegrityAgent()).invoke({"case": case})["case"]
    assert not unsafe.integrity.passed and "is safe" not in unsafe.final_route_advice
    assert RouteRiskAgent(FakeLLM("not json")).run(case).content.advice == draft_advice(case.route_tools)[0]


def test_model_prompt_carries_only_aggregate_tool_output() -> None:
    llm = FakeLLM("{}")
    rows = tools(("route-1", 10, 1), ("route-2", 12, 2))  # one choice: the facts go at once
    RouteRiskAgent(llm).run(CaseRecord(id="c1", country="lk", region="lk", route_tools=rows))
    assert set(json.loads(llm.prompts[0])["routes"][0]) == {
        "route_id", "time_minutes", "distance_km", "exposure_count", "suggested", "lowest_exposure", "allowed",
        "beyond_extra_time",
        "extra_minutes", "area_distance_km", "area_km_less_than_fastest", "reports_passed", "newest_report_days_ago",
        "report_peak_times", "incident_categories", "safety_concerns", "areas", "police_nearby", "help_points"}


def test_route_graph_finishes_with_audited_agent_advice() -> None:
    case = CaseRecord(id="c1", country="lk", region="lk", route_tools=tools(("route-1", 10, 3), ("route-2", 13, 0)))
    result = build_route_graph(RouteRiskAgent(), IntegrityAgent()).invoke({"case": case})
    output = result["case"]
    assert result["route_revisions"] == 0
    assert output.integrity.passed and output.integrity.reason == "route_advice_consistent"
    assert output.final_route_advice == output.route_risk.advice
    assert [t.route_id for t in output.route_tools] == ["route-1", "route-2"]


def test_rejected_draft_is_revised_once_then_templated() -> None:
    case = CaseRecord(id="c1", country="lk", region="lk", route_tools=tools(("route-1", 10, 3)))
    llm = FakeLLM(json.dumps({"advice": "Route 1 is safe."}))

    class AlwaysUnsafe(RouteRiskAgent):
        def run(self, case_record):  # noqa: ANN001
            message = super().run(case_record)
            message.content.advice = "Route 1 is safe."
            return message

    result = build_route_graph(AlwaysUnsafe(llm), IntegrityAgent()).invoke({"case": case})
    assert result["route_revisions"] == 1
    assert result["case"].integrity.reason == "unsafe_claim"
    assert valid_route_wording(result["case"].final_route_advice)


# --- API ------------------------------------------------------------------------------------------

def osrm_transport(routes: list[list[tuple[float, float]]]) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        payload = {"code": "Ok", "routes": [
            {"duration": 600.0, "geometry": {"coordinates": [[lng, lat] for lat, lng in r]}} for r in routes]}
        return httpx.Response(200, json=payload)
    return httpx.MockTransport(handler)


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("APP_ENV", "dev")
    app = create_app()

    async def no_areas(query):  # noqa: ANN001
        return [MIDDLE_AREA]

    app.state.hotspot_source = no_areas
    with TestClient(app) as connection:
        yield connection


def plan(client: TestClient, **extra) -> dict:
    response = client.post("/journeys/routes", headers=TRAVELLER, json={
        "from": {"lat": ORIGIN[0], "lng": ORIGIN[1]}, "to": {"lat": DESTINATION[0], "lng": DESTINATION[1]},
        "mode": "walk", **extra})
    assert response.status_code == 200, response.text
    return response.json()


def test_routes_endpoint_with_street_network_and_background_advice(client, monkeypatch) -> None:
    monkeypatch.setattr(routing, "transport", osrm_transport([DIRECT, DETOUR]))
    body = plan(client, time_period="night")
    assert body["uses_street_network"] and not body["pedestrian_profile_available"]
    assert body["recommended_route_id"] == "route-2"
    assert [r["recommended"] for r in body["routes"]] == [False, True]
    assert "recommended_lower_exposure" in body["reason_codes"] and "walking_follows_roads" in body["reason_codes"]
    assert check_wording(body["reasoning"])
    assert set(body["routes"][0]["geometry"][0]) == {"lat", "lng"}
    assert body["advice"]["status"] == "pending"
    # TestClient runs background tasks after the response; the agent ran there.
    advice = client.get(f"/journeys/routes/{body['advice']['case_id']}/advice").json()
    # With no model, the reasoning built from tool output is shown, and says so.
    assert advice["status"] == "ready" and advice["estimate"] is True and advice["source"] == "template"
    assert advice["advice"] == body["reasoning"] and advice["recommended_route_id"] == "route-2"
    assert advice["picked_by"] == "rules"


def test_agents_never_run_before_the_response(client, monkeypatch) -> None:
    calls: list[str] = []
    monkeypatch.setattr("app.modules.journeys.jobs.run_route_advice", lambda case_id: calls.append(case_id))
    monkeypatch.setattr(RouteRiskAgent, "run", lambda *a: (_ for _ in ()).throw(AssertionError("agent ran")))
    body = plan(client)
    assert calls == [body["advice"]["case_id"]]


def test_the_chosen_extra_time_shapes_the_comparison(client, monkeypatch) -> None:
    monkeypatch.setattr(routing, "transport", osrm_transport([DIRECT, VERY_LONG_DETOUR]))
    default = plan(client)
    assert default["extra_time"] == "default" and default["extra_time_limits"] == {"default": 15, "more": 30}
    assert default["hidden_route"]["extra_time"] == "any" and default["hidden_route"]["extra_minutes"] >= 33
    anything = plan(client, extra_time="any")
    assert anything["hidden_route"] is None and len(anything["routes"]) > len(default["routes"])
    assert client.post("/journeys/routes", json={
        "from": {"lat": ORIGIN[0], "lng": ORIGIN[1]}, "to": {"lat": DESTINATION[0], "lng": DESTINATION[1]},
        "mode": "walk", "extra_time": "forever"}).status_code == 422


@pytest.mark.parametrize("extra_time", ["default", "more", "any"])
def test_more_extra_time_never_loses_a_shorter_way_round(client, monkeypatch, extra_time: str) -> None:
    # The street network offers a clear route about 23 minutes longer; a much
    # shorter one is found only by asking for ways round the area.
    far = line(ORIGIN, (6.9100, 79.8740), DESTINATION)
    at_once, way_round = osrm_transport([DIRECT, far]).handler, osrm_transport([DETOUR]).handler

    def answer(request: httpx.Request) -> httpx.Response:
        # Ways round an area go through two or more points beside it.
        points = request.url.path.rsplit("/", 1)[-1].split(";")
        return way_round(request) if len(points) >= 4 else at_once(request)

    monkeypatch.setattr(routing, "transport", httpx.MockTransport(answer))
    body = plan(client, extra_time=extra_time)
    suggested = next(r for r in body["routes"] if r["id"] == body["recommended_route_id"])
    assert suggested["exposure_count"] == 0 and suggested["extra_minutes"] < 10


def test_routing_service_down_returns_approximate_lines(client) -> None:
    body = plan(client)
    assert body["uses_street_network"] is False
    assert "approximate_geometry" in body["reason_codes"]


def test_the_shared_router_answers_when_the_own_one_is_not_running(client, monkeypatch) -> None:
    monkeypatch.setenv("OSRM_REGIONS", '{"lk": {"walk": "http://foot.local"}}')
    get_journey_settings.cache_clear()
    shared = osrm_transport([DIRECT, DETOUR]).handler

    def answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503) if request.url.host == "foot.local" else shared(request)

    monkeypatch.setattr(routing, "transport", httpx.MockTransport(answer))
    body = plan(client)
    assert body["uses_street_network"] and not body["pedestrian_profile_available"]
    monkeypatch.setattr(routing, "transport", osrm_transport([DIRECT, DETOUR]))
    assert plan(client)["pedestrian_profile_available"]


def test_hotspot_data_unavailable_is_stated(client) -> None:
    async def broken(query):  # noqa: ANN001
        raise RuntimeError("down")

    client.app.state.hotspot_source = broken
    body = plan(client)
    assert body["hotspot_data_available"] is False and body["evidence_level"] == "insufficient"
    assert "no_reported_areas_nearby" in body["reason_codes"]


def test_travel_mode_must_be_enabled_and_valid(client) -> None:
    response = client.post("/journeys/routes", json={"from": {"lat": 6.9, "lng": 79.85},
                                                     "to": {"lat": 6.91, "lng": 79.85}, "mode": "fly"})
    assert response.status_code == 422


def test_place_search_parses_dedupes_and_bounds(client, monkeypatch) -> None:
    feature = lambda lng, lat, osm=1: {"geometry": {"coordinates": [lng, lat]},  # noqa: E731
                                       "properties": {"name": "Fictional Station", "osm_type": "N", "osm_id": osm,
                                                      "city": "Colombo", "district": "Fort"}}
    payload = {"features": [feature(79.85, 6.93), feature(79.85, 6.93), feature(2.35, 48.85, 2)]}
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=payload)

    monkeypatch.setattr(places, "transport", httpx.MockTransport(handler))
    body = client.post("/journeys/search-places", json={"query": "fort"}).json()
    assert [p["name"] for p in body["places"]] == ["Fictional Station"]
    assert body["places"][0]["context"] == "Fort, Colombo"
    assert seen[0].url.params["bbox"] == "79.5,5.8,82.0,9.9"  # from country config, not code


def test_place_search_unavailable_is_503(client) -> None:
    assert client.post("/journeys/search-places", json={"query": "fort"}).status_code == 503


def start_journey(client: TestClient) -> dict:
    response = client.post("/journeys/start", headers=TRAVELLER, json={
        "route_id": "route-1", "mode": "walk", "destination": {"lat": DESTINATION[0], "lng": DESTINATION[1]},
        "destination_label": "Fictional Library", "eta_minutes": 25,
        "geometry": [{"lat": lat, "lng": lng} for lat, lng in DIRECT]})
    assert response.status_code == 200, response.text
    return response.json()


def move(client: TestClient, journey_id: str, point: tuple[float, float]) -> dict:
    response = client.post(f"/journeys/{journey_id}/location", headers=TRAVELLER,
                           json={"location": {"lat": point[0], "lng": point[1]}, "accuracy_m": 12})
    assert response.status_code == 200, response.text
    return response.json()


def test_live_journey_requires_sign_in(client) -> None:
    assert client.post("/journeys/start", json={}).status_code in (401, 422)
    assert client.post("/journeys/x/stop").status_code == 401


def test_position_is_not_stored_unless_sharing(client) -> None:
    journey = start_journey(client)
    assert move(client, journey["id"], ORIGIN)["sharing"] is False
    assert all(s.position is None for s in memory_store.shares.values())


def test_share_track_and_stop_lifecycle(client) -> None:
    journey = start_journey(client)
    share = client.post("/share-sessions", headers=TRAVELLER, json={"journey_id": journey["id"]}).json()
    token = share["token"]
    assert share["tracking_url"].endswith(f"/t/{token}")
    # Only the hash is stored; the raw token exists in that one response.
    assert token not in repr(memory_store.shares)

    waiting = client.get(f"/track/{token}")
    assert waiting.status_code == 200 and waiting.json()["position"] is None
    assert waiting.headers["cache-control"] == "no-store" and waiting.headers["referrer-policy"] == "no-referrer"

    assert move(client, journey["id"], (6.905, 79.85))["sharing"] is True
    seen = client.get(f"/track/{token}").json()
    assert seen["position"] == {"lat": 6.905, "lng": 79.85} and seen["accuracy_m"] == 12
    assert seen["destination_label"] == "Fictional Library" and seen["status"] == "active"
    assert set(seen) == {"status", "call_suggested", "overdue", "mode", "destination", "destination_label", "geometry",
                         "eta_minutes", "position", "accuracy_m", "updated_at", "expires_at"}

    reached = move(client, journey["id"], DESTINATION)
    assert reached["status"] == "arrived" and reached["sharing"] is True  # asked, not ended
    arrived = client.get(f"/track/{token}").json()
    assert arrived["status"] == "arrived" and arrived["position"] is not None and not arrived["call_suggested"]

    assert client.post(f"/journeys/{journey['id']}/stop", headers=TRAVELLER).json()["status"] == "stopped"
    gone = client.get(f"/track/{token}")
    assert gone.status_code == 404 and gone.json() == {"detail": "This journey is not being shared"}
    assert not memory_store.shares and not memory_store.journeys  # nothing is kept


@pytest.mark.parametrize("metres_north,accuracy,arrived", [
    (20, 10, True), (50, 5, False), (20, 80, False), (20, None, True),
])
def test_arrival_needs_to_be_close_and_precise(client, metres_north: float, accuracy, arrived: bool) -> None:
    journey = start_journey(client)
    client.post("/share-sessions", headers=TRAVELLER, json={"journey_id": journey["id"]})
    point = {"lat": DESTINATION[0] + metres_north / 111_320, "lng": DESTINATION[1]}
    response = client.post(f"/journeys/{journey['id']}/location", headers=TRAVELLER,
                           json={"location": point, "accuracy_m": accuracy}).json()
    assert (response["status"] == "arrived") is arrived
    assert response["sharing"] is True


def _shared_arrival(client) -> tuple[dict, str]:
    journey = start_journey(client)
    share = client.post("/share-sessions", headers=TRAVELLER, json={"journey_id": journey["id"]}).json()
    assert move(client, journey["id"], DESTINATION)["status"] == "arrived"
    return journey, share["token"]


def _answer(client, journey: dict, confirmed: bool):
    return client.post(f"/journeys/{journey['id']}/arrival", headers=TRAVELLER, json={"confirmed": confirmed})


def _minutes_left(client, token: str) -> float:
    expires = datetime.fromisoformat(client.get(f"/track/{token}").json()["expires_at"])
    return (expires - datetime.now(UTC)).total_seconds() / 60


def test_an_unanswered_arrival_keeps_the_position_for_an_hour_then_stops(client) -> None:
    from dataclasses import replace

    _, token = _shared_arrival(client)
    assert 59 <= _minutes_left(client, token) <= 60
    # Four minutes unanswered: the contact is told to call, and still sees the dot.
    key, share = next(iter(memory_store.shares.items()))
    memory_store.shares[key] = replace(share, expires_at=share.expires_at - timedelta(minutes=4))
    seen = client.get(f"/track/{token}").json()
    assert seen["call_suggested"] and seen["position"] is not None
    memory_store.shares[key] = replace(share, expires_at=datetime.now(UTC) - timedelta(seconds=1))
    assert client.get(f"/track/{token}").status_code == 404


def test_confirming_arrival_deletes_the_position_and_leaves_a_short_notice(client) -> None:
    journey, token = _shared_arrival(client)
    answered = _answer(client, journey, True).json()
    assert answered["status"] == "stopped" and answered["sharing"] is False and answered["share_expires_at"]
    seen = client.get(f"/track/{token}").json()
    assert seen["status"] == "confirmed" and seen["position"] is None and not seen["call_suggested"]
    assert 29 <= _minutes_left(client, token) <= 30
    assert next(iter(memory_store.shares.values())).position is None
    assert client.post(f"/journeys/{journey['id']}/location", headers=TRAVELLER,
                       json={"location": {"lat": ORIGIN[0], "lng": ORIGIN[1]}}).status_code == 409
    memory_store.purge_expired(datetime.now(UTC) + timedelta(minutes=31))
    assert not memory_store.shares and not memory_store.journeys


def test_keeping_sharing_restores_the_link_and_does_not_ask_again(client) -> None:
    journey, token = _shared_arrival(client)
    kept = _answer(client, journey, False).json()
    assert kept["status"] == "active" and kept["sharing"] is True
    assert _minutes_left(client, token) > 60  # the journey's own lifetime again
    again = client.post(f"/journeys/{journey['id']}/location", headers=TRAVELLER, json={
        "location": {"lat": DESTINATION[0], "lng": DESTINATION[1]}, "accuracy_m": 8, "detect_arrival": False})
    assert again.json()["status"] == "active" and client.get(f"/track/{token}").json()["status"] == "active"


def test_stopping_sharing_deletes_the_saved_journey(client) -> None:
    journey = start_journey(client)
    share = client.post("/share-sessions", headers=TRAVELLER, json={"journey_id": journey["id"]}).json()
    assert client.post(f"/share-sessions/{share['id']}/stop", headers=TRAVELLER).status_code == 200
    assert client.get(f"/track/{share['token']}").status_code == 404
    assert not memory_store.journeys and not memory_store.shares
    assert client.post(f"/journeys/{journey['id']}/location", headers=TRAVELLER,
                       json={"location": {"lat": ORIGIN[0], "lng": ORIGIN[1]}}).status_code == 404


def test_a_new_link_replaces_the_old_one(client) -> None:
    journey = start_journey(client)
    first = client.post("/share-sessions", headers=TRAVELLER, json={"journey_id": journey["id"]}).json()
    second = client.post("/share-sessions", headers=TRAVELLER, json={"journey_id": journey["id"]}).json()
    assert client.get(f"/track/{first['token']}").status_code == 404
    assert client.get(f"/track/{second['token']}").status_code == 200


def test_expired_share_is_indistinguishable_from_unknown(client) -> None:
    journey = start_journey(client)
    share = client.post("/share-sessions", headers=TRAVELLER,
                        json={"journey_id": journey["id"], "expires_minutes": 5}).json()
    record = next(iter(memory_store.shares.values()))
    from dataclasses import replace
    memory_store.shares[record.id] = replace(record, expires_at=datetime.now(UTC) - timedelta(seconds=1))
    expired = client.get(f"/track/{share['token']}")
    unknown = client.get("/track/" + "x" * 43)
    assert expired.status_code == unknown.status_code == 404 and expired.json() == unknown.json()


@pytest.mark.parametrize("eta,requested,minutes", [
    (25, None, 85), (0, None, 60), (144, None, 204), (600, None, 240), (25, 45, 45),
])
def test_a_link_lasts_the_journey_and_an_hour_within_the_maximum(client, eta, requested, minutes) -> None:
    journey = client.post("/journeys/start", headers=TRAVELLER, json={
        "route_id": "route-1", "mode": "walk", "destination": {"lat": DESTINATION[0], "lng": DESTINATION[1]},
        "destination_label": "x", "eta_minutes": eta,
        "geometry": [{"lat": ORIGIN[0], "lng": ORIGIN[1]}, {"lat": DESTINATION[0], "lng": DESTINATION[1]}]}).json()
    share = client.post("/share-sessions", headers=TRAVELLER, json={
        "journey_id": journey["id"], **({"expires_minutes": requested} if requested else {})}).json()
    created = next(iter(memory_store.shares.values())).created_at
    assert round((datetime.fromisoformat(share["expires_at"]) - created).total_seconds() / 60) == minutes


def test_another_traveller_cannot_touch_the_journey(client) -> None:
    journey = start_journey(client)
    client.app.dependency_overrides[get_current_user] = lambda: CurrentUser(
        id=UUID(int=2), email="other@example.invalid", role="traveller")
    try:
        for path in (f"/journeys/{journey['id']}/stop",):
            assert client.post(path).status_code == 404
        assert client.post("/share-sessions", json={"journey_id": journey["id"]}).status_code == 404
    finally:
        client.app.dependency_overrides.clear()


def test_tracking_page_is_static_and_locked_down(client) -> None:
    token = "y" * 43
    page = client.get(f"/t/{token}")
    assert page.status_code == 200 and page.headers["content-type"].startswith("text/html")
    assert token not in page.text
    csp = page.headers["content-security-policy"]
    assert "default-src 'none'" in csp and "connect-src 'self'" in csp and "frame-ancestors 'none'" in csp
    assert page.headers["cache-control"] == "no-store" and page.headers["x-robots-tag"].startswith("noindex")
    assert "/t/{token}" not in client.get("/openapi.json").json()["paths"]


def test_production_without_database_fails_closed(client, monkeypatch) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    client.app.dependency_overrides[get_current_user] = lambda: CurrentUser(
        id=UUID(int=1), email="demo@example.invalid", role="traveller")
    try:
        response = client.post("/share-sessions", json={"journey_id": "x"})
        assert response.status_code == 503
        assert client.get("/track/" + "z" * 43).status_code == 503
    finally:
        client.app.dependency_overrides.clear()


def test_dev_can_keep_journeys_in_memory_while_supabase_is_configured(monkeypatch) -> None:
    from app.modules.journeys import store
    from app.modules.journeys.config import get_journey_settings

    def configured():  # noqa: ANN202
        from app.core.config import get_settings
        return get_settings().model_copy(update={"supabase_url": "https://example.invalid",
                                                 "supabase_secret_key": "fictional"})

    monkeypatch.setattr(store, "get_settings", configured)
    monkeypatch.setattr(store, "SupabaseJourneyStore", lambda: "supabase")
    monkeypatch.setenv("JOURNEY_STORE", "memory")
    for env, expected in (("dev", store.memory_store), ("production", "supabase")):
        monkeypatch.setenv("APP_ENV", env)
        get_journey_settings.cache_clear()
        assert store.get_store() is expected or store.get_store() == expected


# --- routing per region, expiry and retention ---------------------------------------------------

def test_router_picks_the_instance_for_the_region_and_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OSRM_REGIONS", '{"lk": {"walk": "http://foot.local", "drive": "http://car.local"}}')
    get_journey_settings.cache_clear()
    try:
        assert routing.router_for("lk", "walk") == routing.Router("http://foot.local", True)
        assert routing.router_for("lk", "drive").base_url == "http://car.local"
        elsewhere = routing.router_for("xx", "walk")
        assert elsewhere.base_url == get_journey_settings().osrm_base_url and not elsewhere.own_profile
    finally:
        get_journey_settings.cache_clear()


def test_unknown_country_is_not_found_not_a_crash(client: TestClient) -> None:
    response = client.post("/journeys/routes", json={
        "country": "zz", "region": "zz", "from": {"lat": 6.9, "lng": 79.85}, "to": {"lat": 6.91, "lng": 79.86},
        "mode": "walk"})
    assert response.status_code == 404


def test_purge_removes_expired_positions_journeys_and_old_advice() -> None:
    now = datetime.now(UTC)
    past = now - timedelta(seconds=1)
    store = MemoryJourneyStore()
    store.create_journey(JourneyRecord(
        id="j", user_id="u", country="lk", region="lk", mode="walk", status="active", destination=(6.9, 79.8),
        destination_label="", geometry=[(6.9, 79.8), (6.91, 79.81)], eta_minutes=5,
        started_at=now - timedelta(hours=7), expires_at=past))
    store.create_share(ShareRecord(id="s", journey_id="j", token_hash="h", country="lk", region="lk",
                                   created_at=now - timedelta(hours=1), expires_at=past,
                                   position=(6.9, 79.8), position_at=past))
    for case_id, expires in (("old", past), ("kept", now + timedelta(days=1))):
        store.put_advice(AdviceRecord(case_id=case_id, country="lk", region="lk", status="ready",
                                      created_at=now, expires_at=expires))
    for ident, age in (("fresh", timedelta()), ("unshared", timedelta(minutes=3))):
        store.create_journey(JourneyRecord(
            id=ident, user_id="u", country="lk", region="lk", mode="walk", status="active", destination=(6.9, 79.8),
            destination_label="", geometry=[(6.9, 79.8), (6.91, 79.81)], eta_minutes=5,
            started_at=now - age, expires_at=now + timedelta(hours=1)))
    store.purge_expired(now)
    assert store.get_share("s") is None and store.get_journey("j") is None
    # A journey about to be shared stays; one left without a link does not.
    assert store.get_journey("fresh") is not None and store.get_journey("unshared") is None
    assert store.get_advice("old") is None and store.get_advice("kept") is not None


def test_advice_closes_after_an_hour_but_its_trace_is_retained(client: TestClient) -> None:
    now = datetime.now(UTC)
    memory_store.put_advice(AdviceRecord(
        case_id="aged", country="lk", region="lk", status="ready", advice="x", source="template",
        created_at=now - timedelta(hours=2), expires_at=now + timedelta(days=30), trace=[{"sender": "integrity"}]))
    assert client.get("/journeys/routes/aged/advice").status_code == 404
    memory_store.purge_expired(now)
    assert memory_store.get_advice("aged").trace


def test_purge_loop_waits_before_its_first_run_and_survives_failures() -> None:
    calls: list[str] = []

    async def run() -> None:
        stop = asyncio.Event()

        async def sleep(_: float) -> None:
            calls.append("sleep")
            if calls.count("sleep") == 3:
                stop.set()

        def purge() -> None:
            calls.append("purge")
            raise RuntimeError("database down")

        await journey_purge_loop(stop, interval_seconds=1, sleep=sleep, purge=purge)

    asyncio.run(run())
    assert calls == ["sleep", "purge", "sleep", "purge", "sleep"]


@pytest.mark.parametrize("language", ["en", "si", "ta"])
def test_tracking_page_text_comes_from_the_locale_files(language: str) -> None:
    locale = load_locale(language)
    english = load_locale("en")
    for key in tracking_page.KEYS.values():
        assert locale.get(f"tracking_{key}"), (language, key)
        if language != "en":
            assert locale[f"tracking_{key}"] != english[f"tracking_{key}"], (language, key)
    assert locale["tracking_updated"] in tracking_page.render()[0]


# --- backup place search ----------------------------------------------------------------------

def _search(client: TestClient, query: str = "Colombo", lang: str = "si"):
    return client.post("/journeys/search-places", json={"query": query, "lang": lang})


def _providers(monkeypatch, *, photon_ok: bool, key: bool = True) -> list[httpx.URL]:
    seen: list[httpx.URL] = []

    def reply(request: httpx.Request) -> httpx.Response:
        seen.append(request.url)
        if "geoapify" in request.url.host:
            return httpx.Response(200, json={"results": [
                {"name": "කොළඹ", "lat": 6.93, "lon": 79.85, "city": "Colombo", "state": "Western Province"},
                {"address_line1": "Outside", "lat": 13.0, "lon": 80.2}]})
        if not photon_ok:
            raise httpx.ConnectError("refused")
        return httpx.Response(200, json={"features": [{"properties": {"name": "Colombo"},
                                                       "geometry": {"coordinates": [79.85, 6.93]}}]})

    monkeypatch.setattr(places, "transport", httpx.MockTransport(reply))
    if key:
        monkeypatch.setenv("GEOAPIFY_API_KEY", "fictional-key")
    get_journey_settings.cache_clear()
    return seen


def test_photon_is_used_while_it_answers_and_repeats_are_not_asked_again(client, monkeypatch) -> None:
    seen = _providers(monkeypatch, photon_ok=True)
    first, again = _search(client), _search(client)
    assert first.json() == again.json() and first.json()["places"][0]["attribution"] is None
    assert [url.host for url in seen] == ["photon.komoot.io"]


def test_backup_answers_when_photon_refuses_with_attribution(client, monkeypatch) -> None:
    seen = _providers(monkeypatch, photon_ok=False)
    found = _search(client).json()["places"]
    assert [p["name"] for p in found] == ["කොළඹ"]                  # outside the country is dropped
    assert found[0]["attribution"].startswith("Powered by Geoapify")
    backup = seen[-1].params
    assert backup["lang"] == "si" and backup["filter"] == "rect:79.5,5.8,82.0,9.9"
    # Photon is left alone for a while after refusing.
    _search(client, "Kandy")
    assert [url.host for url in seen] == ["photon.komoot.io", "api.geoapify.com", "api.geoapify.com"]


def test_without_a_backup_key_a_refusal_is_reported_and_nothing_leaks(client, monkeypatch, caplog) -> None:
    seen = _providers(monkeypatch, photon_ok=False, key=False)
    with caplog.at_level("DEBUG"):
        assert _search(client, "secret-place").status_code == 503
    assert [url.host for url in seen] == ["photon.komoot.io"]
    assert "secret-place" not in caplog.text


def test_the_backup_key_is_never_logged(client, monkeypatch, caplog) -> None:
    _providers(monkeypatch, photon_ok=False)
    with caplog.at_level("DEBUG"):
        assert _search(client, "Colombo").status_code == 200
    assert "fictional-key" not in caplog.text


@pytest.mark.parametrize("period", ["all", "evening", "night"])
def test_routes_weigh_only_reports_from_the_chosen_time_of_day(client, monkeypatch, period: str) -> None:
    """Claim c19: the traveller's time of day decides which reports the routes are compared against."""
    monkeypatch.setattr(routing, "transport", osrm_transport([DIRECT, DETOUR]))
    asked = []

    async def by_period(query):  # noqa: ANN001
        asked.append(query.time_period)
        return [MIDDLE_AREA] if query.time_period in ("all", "night") else []

    client.app.state.hotspot_source = by_period
    body = plan(client, time_period=period)
    assert asked == [period] and body["time_period"] == period
    assert body["recommended_route_id"] == (None if period == "evening" else "route-2")
