"""Owner A: DBSCAN hotspot clustering, publication floors and the /hotspots endpoint."""

import asyncio
from collections.abc import Iterator

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.modules.hotspots import area_names
from app.modules.hotspots.clustering import EligibleReport, find_hotspots, overall_evidence
from app.modules.hotspots.schemas import Hotspot
from app.modules.reports.service import coarsen
from app.shared.schemas.common import Coordinates
from app.shared.schemas.hotspots import MIN_HOTSPOT_RADIUS_M, HotspotArea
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
    area_names._cache.clear()
    assert asyncio.run(area_names.area_names([(6.91, 79.85)])) == [None]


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
