"""Owner A: police stations along a route, the agent's nearby_help tool, and the audit's police rules."""

import json
from pathlib import Path

import pytest

from app.agents.integrity.agent import IntegrityAgent
from app.agents.orchestrator.graphs import build_route_graph
from app.modules.journeys import help_points, routing
from app.modules.journeys.agent_tools import route_tool_registry, run_tool
from app.modules.journeys.reasoning import audit_route_pick, police_claims_hold
from app.shared.schemas.case_record import CaseRecord, HelpPointFact, RouteToolOutput
from tests.test_journeys import (  # noqa: F401
    DESTINATION,
    DETOUR,
    DIRECT,
    ORIGIN,
    client,
    osrm_transport,
    plan,
)

# ~110 m east of DIRECT, about halfway along; ~900 m from DETOUR.
BESIDE_DIRECT = {"id": "n1", "kind": "police", "name": "Halfway Police Station",
                 "name_si": "අතරමැද පොලිස් ස්ථානය", "name_ta": None, "lat": 6.9100, "lon": 79.8510}
FAR_AWAY = {"id": "n2", "kind": "police", "name": "Far Police Station", "lat": 6.9100, "lon": 79.8700}
NEAR_START = {"id": "w3", "kind": "police", "name": None, "lat": 6.8810, "lon": 79.8495}


@pytest.fixture
def stations(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """A small snapshot in place of the shipped one, so tests do not depend on real stations."""
    def write(*points: dict, raw: str | None = None) -> None:
        (tmp_path / "help_points_lk.json").write_text(
            raw if raw is not None else json.dumps({"points": list(points)}), encoding="utf-8")
        help_points.load.cache_clear()

    monkeypatch.setattr(help_points, "DATA_DIR", tmp_path)
    help_points.load.cache_clear()
    yield write
    help_points.load.cache_clear()


def row(route_id: str, police: int, *points: HelpPointFact, **extra) -> RouteToolOutput:
    return RouteToolOutput(country="lk", region="lk", route_id=route_id, time_minutes=10, distance_km=1,
                           exposure_count=1, allowed=True, police_nearby=police, help_points=list(points), **extra)


STATION = HelpPointFact(name="Halfway Police Station", metres_from_route=110, km_from_start=3.3)


# --- finding stations near a route -----------------------------------------------------------------

def test_only_stations_within_reach_are_found_in_the_order_passed(stations) -> None:
    stations(FAR_AWAY, BESIDE_DIRECT, NEAR_START)
    found = help_points.near_route(DIRECT, "lk")
    assert [h.point.id for h in found] == ["w3", "n1"]
    halfway = found[1]
    assert 100 <= halfway.metres_from_route <= 120 and halfway.metres_from_route % help_points.ROUND_M == 0
    assert 3.2 <= halfway.km_from_start <= 3.4
    assert help_points.near_route(DETOUR, "lk")[0].point.id == "w3"  # the detour shares only the start


def test_the_reach_is_a_parameter_and_a_route_needs_two_points(stations) -> None:
    stations(BESIDE_DIRECT)
    assert help_points.near_route(DIRECT, "lk", within_m=50) == []
    assert help_points.near_route(DIRECT[:1], "lk") == []


def test_names_follow_the_viewers_language_when_mapped(stations) -> None:
    stations(BESIDE_DIRECT, NEAR_START)
    halfway, unnamed = sorted(help_points.load("lk"), key=lambda p: p.id)[:1][0], help_points.load("lk")[1]
    assert halfway.name_in("si") == "අතරමැද පොලිස් ස්ථානය"
    assert halfway.name_in("ta") == "Halfway Police Station"  # no Tamil name mapped
    assert unnamed.name_in("en") is None


@pytest.mark.parametrize("raw", ["not json", '{"points": [{"id": "x"}]}', '{"nothing": []}'])
def test_an_unreadable_snapshot_turns_the_feature_off(stations, raw) -> None:
    stations(raw=raw)
    assert help_points.load("lk") == () and help_points.near_route(DIRECT, "lk") == []


def test_unknown_kinds_bad_positions_and_other_countries_are_ignored(stations) -> None:
    stations({**BESIDE_DIRECT, "kind": "shop"}, {**FAR_AWAY, "lat": 123}, NEAR_START)
    assert [p.id for p in help_points.load("lk")] == ["w3"]
    assert help_points.load("in") == () and help_points.load("../lk") == ()


def test_the_shipped_snapshot_is_police_in_sri_lanka_with_attribution() -> None:
    help_points.load.cache_clear()
    data = json.loads((help_points.DATA_DIR / "help_points_lk.json").read_text(encoding="utf-8"))
    assert "OpenStreetMap" in data["attribution"]
    points = help_points.load("lk")
    assert len(points) > 400 and {p.kind for p in points} == {"police"}
    assert all(5.8 <= p.lat <= 9.9 and 79.5 <= p.lng <= 82.0 for p in points)
    assert len({p.id for p in points}) == len(points)


# --- planning ---------------------------------------------------------------------------------------

def test_planned_routes_carry_the_stations_along_them(client, stations, monkeypatch) -> None:  # noqa: F811
    stations(BESIDE_DIRECT, FAR_AWAY)
    monkeypatch.setattr(routing, "transport", osrm_transport([DIRECT, DETOUR]))
    body = plan(client, language="si")
    direct, detour = body["routes"]
    assert [p["name"] for p in direct["help_points"]] == ["අතරමැද පොලිස් ස්ථානය"]
    assert direct["help_points"][0]["lat"] == 6.91 and direct["help_points"][0]["kind"] == "police"
    assert detour["help_points"] == []


def test_without_a_snapshot_routes_are_planned_as_before(client, stations, monkeypatch) -> None:  # noqa: F811
    monkeypatch.setattr(routing, "transport", osrm_transport([DIRECT, DETOUR]))
    assert all(r["help_points"] == [] for r in plan(client)["routes"])


# --- the agent's tool ---------------------------------------------------------------------------------

def test_nearby_help_gives_names_and_distances_but_no_coordinates() -> None:
    registry = route_tool_registry([row("route-1", 3, STATION), row("route-2", 0)])
    label, result = run_tool(registry, "nearby_help", {"route_id": "route-1"})
    assert label == "nearby_help:route-1"
    assert result["police_stations"] == 3 and result["within_metres"] == help_points.NEAR_ROUTE_M
    assert result["first_passed"] == [{"name": "Halfway Police Station", "metres_from_route": 110,
                                       "km_from_start": 3.3}]
    assert "lat" not in json.dumps(result) and "safe" not in json.dumps(result)
    assert run_tool(registry, "nearby_help", {"route_id": "route-9"})[0] == "nearby_help:refused"


# --- the audit ----------------------------------------------------------------------------------------

def rows(*routes: RouteToolOutput) -> list[dict]:
    return [r.model_dump() for r in routes]


def test_police_may_be_mentioned_only_as_the_tool_found_them() -> None:
    found, none = rows(row("route-1", 1, STATION), row("route-2", 0)), rows(row("route-1", 0), row("route-2", 0))
    assert police_claims_hold("- Halfway Police Station is 110 m from this route.", found)
    assert not police_claims_hold("- There is a police station on this route.", none)
    assert not police_claims_hold("- You pass 2 police stations.", found)
    assert police_claims_hold("- You pass 1 police station.", found)
    assert police_claims_hold("- No mention of anything.", none)


def test_sinhala_and_tamil_police_mentions_are_checked_too() -> None:
    none = rows(row("route-1", 0), row("route-2", 0))
    assert not police_claims_hold("- මෙම මාර්ගයේ පොලිස් ස්ථානයක් ඇත.", none, "si")
    assert not police_claims_hold("- இந்த வழியில் காவல் நிலையம் உள்ளது.", none, "ta")


def test_the_audit_rejects_an_invented_station_and_accepts_the_tools_figures() -> None:
    tools = rows(row("route-1", 1, STATION, suggested=True, lowest_exposure=True), row("route-2", 0))
    good = ("- Take this route.\n- Halfway Police Station is 110 m from it, 3.3 km from the start.\n"
            "- This route has the lowest reported exposure.")
    passed, reason = audit_route_pick(good, tools, "route-1")
    assert passed, reason
    invented = rows(row("route-1", 0, suggested=True, lowest_exposure=True), row("route-2", 0))
    assert audit_route_pick(good, invented, "route-1") == (False, "unfaithful_claim")


def test_route_graph_offers_the_tool_and_keeps_coordinates_out_of_the_case() -> None:
    case = CaseRecord(id="c1", country="lk", region="lk",
                      route_tools=[row("route-1", 1, STATION, suggested=True), row("route-2", 0)])
    result = build_route_graph(None, IntegrityAgent()).invoke({"case": case})["case"]
    assert result.final_route_advice
    dumped = json.dumps(result.model_dump(mode="json"))
    assert '"lat"' not in dumped and '"lng"' not in dumped
