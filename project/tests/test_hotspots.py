"""Owner A: DBSCAN hotspot clustering, publication floors and the /hotspots endpoint."""

import asyncio
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import get_args

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core import db as app_db
from app.core.countries import get_country
from app.modules.hotspots import area_names, job, repository, service
from app.modules.hotspots import store as store_module
from app.modules.hotspots.clustering import (
    EligibleReport,
    find_hotspots,
    geohash,
    overall_evidence,
)
from app.modules.hotspots.schemas import Hotspot
from app.modules.hotspots.store import Snapshot
from app.modules.reports.service import coarsen
from app.shared.schemas.common import Coordinates
from app.shared.schemas.hotspots import MIN_HOTSPOT_RADIUS_M, HotspotArea, HotspotQuery, TimePeriodFilter
from main import create_app

# Fictional points in Colombo, coarsened exactly as reports are before storage.
BASE = coarsen(6.9000, 79.8550)


def cell(north_km: float = 0, east_km: float = 0) -> tuple[float, float]:
    return coarsen(BASE[0] + north_km * 0.009, BASE[1] + east_km * 0.009)


def report(point: tuple[float, float], **extra) -> EligibleReport:
    return EligibleReport(latitude=point[0], longitude=point[1], time_period=extra.pop("time_period", "night"),
                          age_days=extra.pop("age_days", 2), **extra)


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("APP_ENV", "dev")
    with TestClient(create_app()) as connection:
        yield connection


@pytest.mark.parametrize("count", [0, 1, 2])
def test_fewer_than_three_reports_never_form_an_area(count: int) -> None:
    clusters, withheld = find_hotspots([report(cell())] * count)
    assert clusters == []
    assert withheld == (1 if count else 0)
    assert overall_evidence(clusters) == "insufficient"


def test_three_reports_in_one_cell_form_one_coarse_area() -> None:
    clusters, withheld = find_hotspots([report(cell())] * 3)
    assert withheld == 0 and len(clusters) == 1
    area = clusters[0]
    assert area.report_count == 3
    # The data cannot say where inside a 1 km cell a report was.
    assert area.radius_m >= MIN_HOTSPOT_RADIUS_M
    assert round(area.latitude, 3) == area.latitude
    assert area.evidence_level == "limited"


def test_edge_adjacent_cells_join_but_diagonals_do_not_chain() -> None:
    joined, _ = find_hotspots([report(cell(0, 0)), report(cell(0, 1)), report(cell(1, 0))])
    assert len(joined) == 1 and joined[0].report_count == 3
    diagonal, withheld = find_hotspots([report(cell(0, 0)), report(cell(1, 1)), report(cell(2, 2))])
    assert diagonal == [] and withheld == 3


def test_withheld_places_are_counted_not_hidden() -> None:
    clusters, withheld = find_hotspots([report(cell())] * 3 + [report(cell(5, 5)), report(cell(9, 9))])
    assert len(clusters) == 1 and withheld == 2


def test_attributes_aggregate_and_drop_unclear() -> None:
    members = [report(cell(), incident_category="UNWANTED_FOLLOWING", confidence=0.8, severity="high"),
               report(cell(), incident_category="UNWANTED_FOLLOWING", confidence=0.7, time_period="unknown"),
               report(cell(), incident_category="UNCLEAR", confidence=0.6, age_days=9)]
    area = find_hotspots(members)[0][0]
    assert area.incident_categories == ["UNWANTED_FOLLOWING"]
    assert area.peak_time_period == "night"
    assert area.most_recent_report_days_ago == 2
    assert area.mean_confidence == 0.7


def test_confidence_is_null_until_analysis_exists() -> None:
    assert find_hotspots([report(cell())] * 3)[0][0].mean_confidence is None


def test_published_shapes_reject_below_floor() -> None:
    centre = Coordinates(lat=6.9, lng=79.85)
    with pytest.raises(ValidationError):
        HotspotArea(id="a", center=centre, radius_m=500, report_count=2, intensity=1)
    with pytest.raises(ValidationError):
        HotspotArea(id="a", center=centre, radius_m=150, report_count=3, intensity=1)
    with pytest.raises(ValidationError):
        Hotspot(id="a", center=centre, radius_m=500, report_count=2, intensity=1, top_incident_categories=[],
                top_safety_concerns=[], peak_time_period=None, most_recent_report_days_ago=0,
                mean_confidence=None, evidence_level="limited")


def test_endpoint_serves_labelled_synthetic_data_in_dev(client: TestClient) -> None:
    response = client.get("/hotspots", params={"window_days": 60})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["data_source"] == "synthetic"
    assert body["min_reports_per_hotspot"] == 3
    assert body["hotspots"] and all(h["report_count"] >= 3 for h in body["hotspots"])
    assert set(body["hotspots"][0]["center"]) == {"lat", "lng"}
    # No report content or membership is ever published.
    assert all(key not in response.text for key in ("report_id", "grid_id", "redacted", "english_text"))


def test_time_filter_keeps_unknown_time_reports(client: TestClient) -> None:
    every = client.get("/hotspots", params={"window_days": 60}).json()
    night = client.get("/hotspots", params={"window_days": 60, "time_period": "night"}).json()
    assert sum(h["report_count"] for h in night["hotspots"]) <= sum(h["report_count"] for h in every["hotspots"])


@pytest.mark.parametrize("bbox", ["1,2,3", "a,b,c,d", "79,6,82,9", "80,7,79,6"])
def test_bbox_is_bounded_and_validated(client: TestClient, bbox: str) -> None:
    assert client.get("/hotspots", params={"bbox": bbox}).status_code == 422


def test_production_without_database_fails_closed(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    response = client.get("/hotspots")
    assert response.status_code == 503
    assert response.json() == {"detail": "Reported areas are unavailable"}


def test_area_names_are_district_level_and_best_effort(monkeypatch: pytest.MonkeyPatch) -> None:
    feature = {"features": [{"properties": {"name": "A fictional house", "street": "Fictional Lane",
                                            "district": "Kollupitiya", "city": "Colombo"}}]}
    monkeypatch.setattr(area_names, "transport", httpx.MockTransport(lambda r: httpx.Response(200, json=feature)))
    area_names._cache.clear()
    assert asyncio.run(area_names.area_names([(6.91, 79.85)])) == ["Kollupitiya, Colombo"]
    monkeypatch.setattr(area_names, "transport", httpx.MockTransport(lambda r: httpx.Response(500)))
    area_names.reset()
    assert asyncio.run(area_names.area_names([(6.91, 79.85)])) == [None]


def test_an_unreachable_geocoder_is_not_asked_for_every_area_on_every_request(monkeypatch) -> None:
    calls = []

    def refused(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        raise httpx.ConnectError("refused", request=request)

    monkeypatch.setattr(area_names, "transport", httpx.MockTransport(refused))
    centres = [(6.0 + i / 10, 80.0) for i in range(50)]

    async def twice() -> list[list[str | None]]:
        return [await area_names.area_names(centres), await area_names.area_names(centres)]

    assert asyncio.run(twice()) == [[None] * 50, [None] * 50]
    assert len(calls) <= area_names.CONCURRENCY


def test_a_slow_geocoder_does_not_hold_up_the_map(monkeypatch) -> None:
    calls = []

    async def slow(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        await asyncio.sleep(0.1)
        return httpx.Response(200, json={"features": [{"properties": {"city": "Colombo"}}]})

    monkeypatch.setattr(area_names, "transport", httpx.MockTransport(slow))
    monkeypatch.setattr(area_names, "WAIT_SECONDS", 0.01)

    async def run() -> None:
        centres = [(6.91, 79.85)]
        # Answered without the name, and a second request does not look it up again.
        assert await area_names.area_names(centres) == [None]
        assert await area_names.area_names(centres) == [None]
        await asyncio.sleep(0.2)
        assert await area_names.area_names(centres) == ["Colombo"]

    asyncio.run(run())
    assert len(calls) == 1


def test_dev_can_keep_synthetic_areas_while_supabase_is_configured(monkeypatch) -> None:
    from app.modules.hotspots import repository

    def configured():  # noqa: ANN202
        from app.core.config import get_settings
        return get_settings().model_copy(update={"supabase_url": "https://example.invalid",
                                                 "supabase_secret_key": "fictional"})

    monkeypatch.setattr(repository, "get_settings", configured)
    monkeypatch.setenv("HOTSPOT_SOURCE", "synthetic")
    monkeypatch.setenv("APP_ENV", "dev")
    assert repository.uses_synthetic_data()
    monkeypatch.setenv("APP_ENV", "production")
    assert not repository.uses_synthetic_data()


# --- one size of area -------------------------------------------------------------------------------

KILOMETRE = 0.009  # degrees of latitude


def along(*counts: int) -> list[EligibleReport]:
    """Reports in a line of neighbouring cells about 1 km apart."""
    return [EligibleReport(latitude=6.9 + i * KILOMETRE, longitude=79.86, time_period="night", age_days=1)
            for i, count in enumerate(counts) for _ in range(count)]


def test_strays_do_not_stretch_a_busy_square_across_the_district() -> None:
    clusters, withheld = find_hotspots(along(6, 1, 1))
    assert [(c.report_count, c.radius_m) for c in clusters] == [(6, 500.0)]
    assert clusters[0].latitude == pytest.approx(6.9, abs=0.001) and withheld == 2


def test_each_busy_square_of_a_stretched_area_gets_its_own_circle() -> None:
    clusters, withheld = find_hotspots(along(5, 1, 1, 3))
    assert [(c.id, c.report_count, c.radius_m) for c in clusters] == [
        ("hotspot-1", 5, 500.0), ("hotspot-2", 3, 500.0)]
    assert withheld == 2 and clusters[0].intensity == 1.0 > clusters[1].intensity


def test_a_thin_pattern_along_a_road_is_one_circle_on_its_fullest_square() -> None:
    clusters, withheld = find_hotspots(along(1, 2, 1, 1))
    assert [(c.report_count, c.radius_m) for c in clusters] == [(5, 500.0)] and withheld == 0
    assert clusters[0].latitude == pytest.approx(6.9 + KILOMETRE, abs=0.001)


@pytest.mark.parametrize("busy", [3, 7, 9])
def test_one_stray_report_does_not_widen_a_busy_square(busy: int) -> None:
    clusters, withheld = find_hotspots(along(busy, 1))
    assert [(c.report_count, c.radius_m) for c in clusters] == [(busy, 500.0)] and withheld == 1


@pytest.mark.parametrize("counts", [(2, 1), (3, 2), (3, 3), (1, 1, 1), (2, 2, 2, 2), (6, 1, 1)])
def test_every_area_is_the_same_size(counts: tuple[int, ...]) -> None:
    clusters, _ = find_hotspots(along(*counts))
    assert clusters and {c.radius_m for c in clusters} == {MIN_HOTSPOT_RADIUS_M}


# --- the precompute job ---------------------------------------------------------------------------

class FakeHotspotStore:
    def __init__(self, pending: list[int] | None = None) -> None:
        self.snapshots: dict[tuple, Snapshot] = {}
        self.pending, self.delivered, self.fail = list(pending or []), [], False

    def read(self, country, time_period, window_days):
        if self.fail:
            raise RuntimeError("table missing")
        return self.snapshots.get((country, time_period, window_days))

    def write(self, country, time_period, window_days, snapshot):
        self.snapshots[(country, time_period, window_days)] = snapshot

    def pending_invalidations(self, since=None):
        self.asked_since = since
        return list(self.pending)

    def mark_delivered(self, ids, at):
        self.delivered += ids
        self.pending = [i for i in self.pending if i not in ids]


def _live_source(monkeypatch, rows: list[EligibleReport]) -> None:
    for module in (job, service):
        monkeypatch.setattr(module, "uses_synthetic_data", lambda: False)
        monkeypatch.setattr(module, "fetch_eligible", lambda query: rows, raising=False)
    monkeypatch.setattr(service, "_retry_at", 0.0)


def _query(**changes) -> HotspotQuery:
    box = get_country("lk").map_region.bounding_box
    return HotspotQuery(**{"country": "lk", "south": box.south, "west": box.west, "north": box.north,
                           "east": box.east, **changes})


def test_job_stores_areas_by_grid_cell_and_region_then_clears_withdrawals(monkeypatch) -> None:
    _live_source(monkeypatch, [report(cell(), region="western")] * 3)
    store = FakeHotspotStore(pending=[4, 5])
    assert job.refresh(store) == len(get_args(TimePeriodFilter))
    area = store.snapshots[("lk", "all", 30)].clusters[0]
    assert area.region == "western" and len(area.cell_id) == 6 and area.report_count == 3
    assert store.delivered == [4, 5] and store.pending == []


def test_map_reads_the_stored_snapshot_and_falls_back_when_it_cannot_be_trusted(monkeypatch) -> None:
    stored = find_hotspots([report(cell())] * 4)[0]
    live = [report(cell())] * 3
    _live_source(monkeypatch, live)
    store = FakeHotspotStore()
    monkeypatch.setattr(service, "make_store", lambda: store)
    now = datetime.now(UTC)
    count = lambda query: service._read_clusters(query, False)[0][0].report_count  # noqa: E731

    assert count(_query()) == 3                                      # nothing stored yet
    store.write("lk", "all", 30, Snapshot(now, 0, stored))
    assert count(_query()) == 4                                      # served from the snapshot
    assert store.asked_since == now                                  # withdrawals since it was saved
    assert count(_query(window_days=7)) == 3                         # a window the job does not keep
    store.pending = [1]
    assert count(_query()) == 3                                      # a report was just withdrawn
    store.pending = []
    store.write("lk", "all", 30, Snapshot(now - timedelta(hours=2), 0, stored))
    assert count(_query()) == 3                                      # the job is behind
    store.fail = True
    assert count(_query()) == 3                                      # table missing: cluster live


def test_snapshot_areas_are_limited_to_the_requested_box(monkeypatch) -> None:
    _live_source(monkeypatch, [])
    store = FakeHotspotStore()
    store.write("lk", "all", 30, Snapshot(datetime.now(UTC), 2, find_hotspots([report(cell())] * 3)[0]))
    monkeypatch.setattr(service, "make_store", lambda: store)
    away = _query(south=9.0, north=9.5, west=80.0, east=80.5)
    assert service._read_clusters(away, False)[0] == []
    assert service._read_clusters(_query(), True)[1] == 2


class Recorded:
    """A database client that notes every call made on each table."""

    def __init__(self, rows: dict[str, list[dict]] | None = None) -> None:
        self.rows, self.calls = rows or {}, []

    def table(self, name: str):
        outer = self

        class Query:
            def __getattr__(self, step: str):
                def call(*args, **kwargs):
                    outer.calls.append((name, step, args))
                    return self
                return call

            def execute(self):
                return type("Result", (), {"data": outer.rows.get(name, [])})()

        return Query()

    def args(self, table: str, step: str) -> list:
        return [args[0] for name, called, args in self.calls if (name, called) == (table, step)]


def _database_store(client: Recorded) -> store_module.SupabaseHotspotStore:
    built = store_module.SupabaseHotspotStore.__new__(store_module.SupabaseHotspotStore)
    built._db = client
    return built


def test_saved_areas_have_a_slot_that_older_backends_never_write() -> None:
    client = Recorded({"hotspot_runs": [{"computed_at": "2026-01-01T00:00:00+00:00", "suppressed_area_count": 0}]})
    saved = _database_store(client)
    saved.write("lk", "all", 30, Snapshot(datetime.now(UTC), 0, find_hotspots([report(cell())] * 3)[0]))
    saved.read("lk", "all", 30)
    # Older code uses the plain number of days; the table allows up to 365.
    slot = 30 + store_module.AREA_RULES_SLOT
    assert 30 < slot <= 365
    assert [row["window_days"] for row in client.args("hotspot_areas", "insert")[0]] == [slot]
    assert client.args("hotspot_runs", "upsert")[0]["window_days"] == slot
    matched = client.args("hotspot_areas", "match") + client.args("hotspot_runs", "match")
    assert matched and all(key["window_days"] == slot for key in matched)


def test_a_withdrawal_handled_by_another_backend_still_counts() -> None:
    client = Recorded()
    saved = _database_store(client)
    saved.pending_invalidations()
    assert client.args("report_outbox", "is_") == ["delivered_at"] and not client.args("report_outbox", "or_")
    saved.pending_invalidations(datetime(2026, 1, 1, tzinfo=UTC))
    assert client.args("report_outbox", "or_") == [
        'delivered_at.is.null,created_at.gt."2026-01-01T00:00:00+00:00"']


def test_geohash_matches_the_published_reference_value() -> None:
    assert geohash(57.64911, 10.40744, 11) == "u4pruydqqvj"


# --- only classified reports reach the map --------------------------------------------------------

class FakeQuery:
    def __init__(self, rows: list[dict], fail: bool = False) -> None:
        self.rows, self.fail = rows, fail

    def __getattr__(self, name):
        def step(*args, **kwargs):
            if name == "eq" and args[0] == "state":
                self.rows = [r for r in self.rows if r["state"] == args[1]]
            if name == "in_":
                self.rows = [r for r in self.rows if r[args[0]] in args[1]]
            return self
        return step

    def execute(self):
        if self.fail:
            raise RuntimeError("table unavailable")
        return type("Result", (), {"data": list(self.rows)})()


def test_reports_beyond_the_first_page_are_read(monkeypatch) -> None:
    rows = [{"report_id": str(i)} for i in range(2_500)]
    asked: list[tuple[int, int]] = []

    class Paged(FakeQuery):
        def range(self, start: int, end: int):
            asked.append((start, end))
            self.rows = rows[start:end + 1]
            return self

    client = type("Client", (), {"table": lambda self, name: Paged([])})()
    query = HotspotQuery(country="lk", region=None, south=5.9, west=79.5, north=9.9, east=81.9)
    assert len(repository._eligible_rows(client, query, datetime.now(UTC))) == 2_500
    assert asked == [(0, 999), (1000, 1999), (2000, 2999)]


def _database(monkeypatch, analyses, cases=(), checks=(), *, broken: str | None = None):
    point = cell()
    now = datetime.now(UTC).isoformat()
    tables = {
        "hotspot_eligible_reports": [
            {"report_id": i, "region": "western", "centroid_latitude": point[0], "centroid_longitude": point[1],
             "time_period": "night", "received_at": now} for i in "abcdef"],
        "report_analyses": list(analyses), "report_cases": list(cases),
        "report_integrity_checks": list(checks),
    }
    client = type("Client", (), {"table": lambda self, name: FakeQuery(tables[name], name == broken)})()
    monkeypatch.setattr(app_db, "get_admin_client", lambda: client)


def _analysis(report_id: str, state: str = "completed") -> dict:
    done = state == "completed"
    return {"report_id": report_id, "state": state, "incident_type": "verbal_harassment" if done else None,
            "severity": "medium" if done else None, "confidence": "0.80" if done else None}


def test_only_accepted_reports_are_clustered(monkeypatch) -> None:
    _database(monkeypatch,
              [_analysis("a"), _analysis("b"), _analysis("c"), _analysis("d"), _analysis("e", "pending"),
               _analysis("f", "failed")],
              [{"report_id": "d", "state": "dismissed"}, {"report_id": "c", "state": "confirmed"}])
    reports = repository._supabase_reports(_query())
    # a and b needed no review, c was confirmed; not dismissed, pending or failed.
    assert len(reports) == 3
    assert {r.incident_category for r in reports} == {"verbal_harassment"}
    assert {(r.severity, r.confidence) for r in reports} == {("medium", 0.8)}
    area = find_hotspots(reports)[0][0]
    assert area.incident_categories == ["verbal_harassment"] and area.mean_confidence == 0.8


@pytest.mark.parametrize("state,counted", [
    ("open", False), ("in_review", False), ("info_requested", False), ("dismissed", False), ("confirmed", True)])
def test_a_report_awaiting_review_is_not_on_the_map(monkeypatch, state: str, counted: bool) -> None:
    _database(monkeypatch, [_analysis(i) for i in "abcd"], [{"report_id": "d", "state": state}])
    assert len(repository._supabase_reports(_query())) == (4 if counted else 3)


@pytest.mark.parametrize("flags", [
    ["possible_duplicate"], ["possible_spam", "repeated_words"], ["possible_spam", "similar_report_burst"]])
def test_a_report_flagged_by_the_anomaly_checks_is_not_on_the_map(monkeypatch, flags: list[str]) -> None:
    _database(monkeypatch, [_analysis(i) for i in "abcd"],
              checks=[{"report_id": "c", "flags": []}, {"report_id": "d", "flags": flags}])
    # a and b have no check and c's found nothing.
    assert len(repository._supabase_reports(_query())) == 3


def test_a_garbage_report_is_not_on_the_map(monkeypatch) -> None:
    _database(monkeypatch, [*(_analysis(i) for i in "abc"), {**_analysis("d"), "incident_type": "garbage"}])
    reports = repository._supabase_reports(_query())
    assert len(reports) == 3 and "garbage" not in {r.incident_category for r in reports}


def test_a_confirming_review_outweighs_a_garbage_label(monkeypatch) -> None:
    _database(monkeypatch, [_analysis("a"), _analysis("b"), {**_analysis("c"), "incident_type": "garbage"}],
              [{"report_id": "c", "state": "confirmed"}])
    assert len(repository._supabase_reports(_query())) == 3


def test_a_confirmed_case_does_not_clear_an_anomaly_flag(monkeypatch) -> None:
    _database(monkeypatch, [_analysis(i) for i in "abcd"], [{"report_id": "d", "state": "confirmed"}],
              [{"report_id": "d", "flags": ["possible_duplicate"]}])
    assert len(repository._supabase_reports(_query())) == 3


@pytest.mark.parametrize("state", ["open", "dismissed"])
def test_flags_never_let_an_unaccepted_report_through(monkeypatch, state: str) -> None:
    _database(monkeypatch, [_analysis(i) for i in "abcd"], [{"report_id": "d", "state": state}],
              [{"report_id": "d", "flags": []}])
    assert len(repository._supabase_reports(_query())) == 3


@pytest.mark.parametrize("table", ["report_analyses", "report_cases", "report_integrity_checks"])
def test_unreadable_review_data_never_falls_back_to_unchecked_reports(monkeypatch, table: str) -> None:
    _database(monkeypatch, [_analysis(i) for i in "abc"], broken=table)
    with pytest.raises(repository.MapDataError):
        repository._supabase_reports(_query())


@pytest.mark.parametrize("accepted,published", [("ab", 0), ("abc", 1)])
def test_the_map_publishes_an_area_only_from_three_accepted_reports(monkeypatch, accepted: str,
                                                                    published: int) -> None:
    """The privacy floor (claim c14) from the database rows to the published response."""
    _database(monkeypatch, [_analysis(i) for i in accepted])
    monkeypatch.setattr(repository, "uses_synthetic_data", lambda: False)
    monkeypatch.setattr(service, "uses_synthetic_data", lambda: False)
    monkeypatch.setattr(service, "_snapshot", lambda query: None)

    async def no_names(centres):
        return [None] * len(centres)

    monkeypatch.setattr(area_names, "area_names", no_names)
    response = asyncio.run(service.list_hotspots(_query()))
    assert len(response.hotspots) == published and response.min_reports_per_hotspot == 3
    assert response.suppressed_area_count == 1 - published
    for area in response.hotspots:
        # Only a coarse area goes out: no report, no narrative, nothing finer than the grid.
        assert area.report_count >= 3 and area.radius_m >= MIN_HOTSPOT_RADIUS_M
        assert (area.center.lat, area.center.lng) == pytest.approx(cell(), abs=0.001)
    assert "report_id" not in response.model_dump_json()


def test_a_precise_location_is_stored_only_as_its_grid_cell() -> None:
    near, further = (6.90012, 79.85507), (6.90139, 79.85571)
    assert coarsen(*near) == coarsen(*further) == BASE
    assert coarsen(*near) != near
