"""Owner A: Gap 4, every route is exposed. Support when no route avoids the reported areas."""

import asyncio
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from test_journeys import (  # noqa: F401 - the client fixture is used by name
    DESTINATION,
    DETOUR,
    DIRECT,
    LONG_DETOUR,
    MIDDLE_AREA,
    ORIGIN,
    TRAVELLER,
    VERY_LONG_DETOUR,
    client,
    move,
    osrm_transport,
    plan,
    start_journey,
)

from app.modules.journeys import routing, service
from app.modules.journeys.schemas import RoutesRequest
from app.modules.journeys.store import JourneyRecord, memory_store
from app.shared.schemas.common import Coordinates
from app.shared.schemas.hotspots import HotspotArea

# On DETOUR's bend, about 1.1 km east of DIRECT: only DETOUR enters it.
EAST_AREA_AT = (6.9100, 79.8600)


def spot(at: tuple[float, float], reports: int, id: str) -> HotspotArea:
    return HotspotArea(id=id, center=Coordinates(lat=at[0], lng=at[1]), radius_m=500, report_count=reports,
                       intensity=1.0, weight=1.0, incident_categories=["UNWANTED_FOLLOWING"])


BOTH = [spot((6.91, 79.85), 5, "hotspot-1"), spot(EAST_AREA_AT, 5, "hotspot-2")]


# --- which comparisons count as "every route exposed" ---------------------------------------------

def test_every_route_entering_an_area_is_all_exposed() -> None:
    result = routing.compare_routes([(DIRECT, 0), (DETOUR, 0)], BOTH, "walk")
    assert [r.avoidable_passed for r in result.routes] == [1, 1]
    assert result.clear_id is None and result.hidden is None
    assert result.all_exposed is True


def test_a_route_avoiding_the_areas_is_not_all_exposed() -> None:
    assert routing.compare_routes([(DIRECT, 0), (DETOUR, 0)], [MIDDLE_AREA], "walk").all_exposed is False


def test_a_clear_route_needing_more_extra_time_is_not_all_exposed() -> None:
    # Shown but beyond the extra time ("A longer route avoids them"), or held back
    # for more extra time ("hidden route"): both have their own message.
    longer = routing.compare_routes([(DIRECT, 0), (LONG_DETOUR, 0)], [MIDDLE_AREA], "walk")
    hidden = routing.compare_routes([(DIRECT, 0), (VERY_LONG_DETOUR, 0)], [MIDDLE_AREA], "walk")
    assert longer.clear_id is not None and longer.all_exposed is False
    assert hidden.hidden is not None and hidden.all_exposed is False


def test_areas_only_at_the_start_or_destination_are_not_all_exposed() -> None:
    # Every route must cross an area around an endpoint, so it cannot count.
    result = routing.compare_routes([(DIRECT, 0), (DETOUR, 0)], BOTH, "walk", avoidable=[])
    assert result.all_exposed is False


# --- reports at other times of day ----------------------------------------------------------------

def _request(**extra) -> RoutesRequest:
    return RoutesRequest.model_validate({
        "from": {"lat": ORIGIN[0], "lng": ORIGIN[1]}, "to": {"lat": DESTINATION[0], "lng": DESTINATION[1]},
        "mode": "walk", **extra})


def _by_period(counts: dict[str, int]):
    """A hotspot source whose areas differ by time of day, as the real map's do."""
    async def source(query):
        reports = counts.get(query.time_period, 0)
        return [spot((6.91, 79.85), reports, "hotspot-1")] if reports >= 3 else []
    return source


def test_reports_are_counted_per_time_of_day_on_each_route() -> None:
    routes = routing.compare_routes([(DIRECT, 0), (DETOUR, 0)], BOTH, "walk").routes
    counts = asyncio.run(service._reports_by_time(_request(), _by_period({"night": 7, "morning": 3}), routes))
    assert counts["route-1"] == {"morning": 3, "afternoon": 0, "evening": 0, "night": 7, "late_night": 0}
    # DETOUR does not enter that area at any time.
    assert set(counts["route-2"].values()) == {0}


def test_no_counts_when_any_time_of_day_cannot_be_read() -> None:
    async def broken(query):
        if query.time_period == "evening":
            raise RuntimeError("map unavailable")
        return BOTH

    routes = routing.compare_routes([(DIRECT, 0), (DETOUR, 0)], BOTH, "walk").routes
    # A partial picture could point to a time that only looks quieter.
    assert asyncio.run(service._reports_by_time(_request(), broken, routes)) == {}


def test_the_routes_endpoint_flags_every_route_exposed_with_counts_per_time(client, monkeypatch) -> None:  # noqa: F811
    monkeypatch.setattr(routing, "transport", osrm_transport([DIRECT, DETOUR]))

    async def areas(query):
        return BOTH if query.time_period in ("all", "night") else BOTH[:1]

    client.app.state.hotspot_source = areas
    body = plan(client, time_period="night")
    assert body["all_routes_exposed"] is True
    by_time = {r["id"]: r["reports_by_time"] for r in body["routes"]}
    assert all(by_time.values())
    assert all(counts["night"] == 5 for counts in by_time.values())


def test_counts_per_time_are_left_out_when_a_route_avoids_the_areas(client, monkeypatch) -> None:  # noqa: F811
    monkeypatch.setattr(routing, "transport", osrm_transport([DIRECT, DETOUR]))
    body = plan(client)
    assert body["all_routes_exposed"] is False
    assert all(r["reports_by_time"] is None for r in body["routes"])


# --- overdue --------------------------------------------------------------------------------------

def _shared(client):  # noqa: F811
    journey = start_journey(client)  # 25 minutes expected
    token = client.post("/share-sessions", headers=TRAVELLER, json={"journey_id": journey["id"]}).json()["token"]
    return journey, token


def _started_ago(journey_id: str, minutes: float) -> None:
    record = memory_store.journeys[journey_id]
    memory_store.journeys[journey_id] = replace(record, started_at=datetime.now(UTC) - timedelta(minutes=minutes))


@pytest.mark.parametrize("eta,overdue_after", [(25, 40), (60, 90), (10, 25)])
def test_overdue_is_the_expected_time_plus_half_and_at_least_15_minutes(eta: float, overdue_after: float) -> None:
    started = datetime(2026, 12, 7, 18, 0, tzinfo=UTC)
    assert service.overdue_at(_record(started, eta)) == started + timedelta(minutes=overdue_after)


def _record(started: datetime, eta: float) -> JourneyRecord:
    return JourneyRecord(id="j", user_id="u", country="lk", region="lk", mode="walk", status="active",
                         destination=DESTINATION, destination_label="", geometry=DIRECT, eta_minutes=eta,
                         started_at=started, expires_at=started + timedelta(hours=6))


def test_the_contact_is_told_when_she_is_overdue(client) -> None:  # noqa: F811
    journey, token = _shared(client)
    move(client, journey["id"], ORIGIN)
    on_time = client.get(f"/track/{token}").json()
    assert on_time["overdue"] is False and on_time["call_suggested"] is False

    _started_ago(journey["id"], 41)
    late = client.get(f"/track/{token}").json()
    # Worked out on the server: it shows even if her phone stops sending.
    assert late["overdue"] is True and late["call_suggested"] is True and late["status"] == "active"
    # Her own app hears it with the next position it sends.
    assert move(client, journey["id"], ORIGIN)["overdue"] is True


def test_an_arrival_is_never_overdue(client) -> None:  # noqa: F811
    journey, token = _shared(client)
    _started_ago(journey["id"], 120)
    assert move(client, journey["id"], DESTINATION)["status"] == "arrived"
    seen = client.get(f"/track/{token}").json()
    assert seen["status"] == "arrived" and seen["overdue"] is False


def test_the_tracking_page_has_the_overdue_warning_in_every_language() -> None:
    from app.modules.journeys import tracking_page

    texts = tracking_page.strings()
    assert all(texts[lang]["overdue"] for lang in tracking_page.LANGUAGES)
    assert "j.overdue ? S.overdue" in tracking_page.render()[0]
