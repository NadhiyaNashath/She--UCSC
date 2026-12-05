"""Owner A: tracking links in logs, limits on the open journey endpoints, and
what only APP_ENV=dev may switch on."""

import logging
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.logging import PrivateShareAccessFilter
from app.modules.journeys import rate_limit
from app.modules.journeys.config import get_journey_settings
from app.modules.journeys.store import memory_store
from main import create_app

TOKEN = "fictional-tracking-token-0123456789abcdefghij"
TRIP = {"from": {"lat": 6.9271, "lng": 79.8612}, "to": {"lat": 6.9101, "lng": 79.8654},
        "mode": "walk", "time_period": "night"}
HOSTED = "https://fictional.supabase.co"


@pytest.mark.parametrize("path", [f"/track/{TOKEN}", f"/t/{TOKEN}", f"/t/{TOKEN}?lang=si"])
def test_journey_tracking_tokens_are_redacted_in_access_logs(path: str) -> None:
    record = logging.LogRecord("uvicorn.access", logging.INFO, "test", 1,
                               '%s - "%s %s HTTP/%s" %d', ("127.0.0.1", "GET", path, "1.1", 200), None)
    assert PrivateShareAccessFilter().filter(record)
    assert TOKEN not in record.getMessage() and "[redacted]" in record.getMessage()


@pytest.fixture
def api(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("APP_ENV", "dev")
    app = create_app()

    async def no_areas(query):  # noqa: ANN001
        return []

    app.state.hotspot_source = no_areas
    with TestClient(app) as client:
        yield client


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer not-a-token"}])
def test_without_a_session_routes_are_compared_but_nothing_is_saved(api: TestClient, headers: dict) -> None:
    response = api.post("/journeys/routes", json=TRIP, headers=headers)
    assert response.status_code == 200 and response.json()["routes"]
    advice = response.json()["advice"]
    assert advice["status"] == "unavailable" and memory_store.get_advice(advice["case_id"]) is None


def test_a_signed_in_traveller_gets_saved_advice(api: TestClient) -> None:
    advice = api.post("/journeys/routes", json=TRIP, headers={"X-Dev-Role": "traveller"}).json()["advice"]
    assert advice["status"] == "pending" and memory_store.get_advice(advice["case_id"]) is not None


@pytest.mark.parametrize("path,payload,setting", [
    ("/journeys/routes", TRIP, "ROUTE_REQUESTS_PER_MINUTE"),
    ("/journeys/search-places", {"query": "Fort"}, "PLACE_SEARCH_REQUESTS_PER_MINUTE"),
])
def test_open_journey_endpoints_are_limited_per_address(
        api: TestClient, monkeypatch: pytest.MonkeyPatch, path: str, payload: dict, setting: str) -> None:
    monkeypatch.setenv(setting, "2")
    get_journey_settings.cache_clear()
    now = [1000.0]
    monkeypatch.setattr(rate_limit, "clock", lambda: now[0])
    assert [api.post(path, json=payload).status_code != 429 for _ in range(2)] == [True, True]
    refused = api.post(path, json=payload)
    assert refused.status_code == 429 and refused.headers["retry-after"] == "60"

    async def from_elsewhere(scope, receive, send):  # noqa: ANN001
        await api.app({**scope, "client": ("203.0.113.9", 5000)}, receive, send)

    other = TestClient(from_elsewhere)
    assert other.post(path, json=payload).status_code != 429
    now[0] += 60
    assert api.post(path, json=payload).status_code != 429


@pytest.mark.parametrize("url", [HOSTED, "http://192.168.1.20:54321", "https://localhost.example.com"])
def test_dev_refuses_a_database_that_is_not_local(url: str) -> None:
    with pytest.raises(RuntimeError, match="APP_ENV=dev"):
        Settings(app_env="dev", supabase_url=url).validate_startup()


@pytest.mark.parametrize("app_env,url", [
    ("dev", None), ("dev", "http://localhost:54321"), ("dev", "http://127.0.0.1:54321"),
    ("dev", "http://[::1]:54321"), ("production", HOSTED),
])
def test_dev_beside_a_local_database_and_production_start(app_env: str, url: str | None) -> None:
    Settings(app_env=app_env, supabase_url=url).validate_startup()


def test_outside_dev_the_share_link_address_is_required(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("TRACKING_PAGE_BASE_URL")
    get_journey_settings.cache_clear()
    with pytest.raises(RuntimeError, match="TRACKING_PAGE_BASE_URL"), TestClient(create_app()):
        pass
    monkeypatch.setenv("TRACKING_PAGE_BASE_URL", "https://api.example.invalid")
    get_journey_settings.cache_clear()
    with TestClient(create_app()) as client:
        assert client.get("/health").status_code == 200


@pytest.mark.parametrize("app_env,dev", [("dev", True), ("production", False)])
def test_api_documents_and_the_dev_header_exist_only_in_dev(
        monkeypatch: pytest.MonkeyPatch, app_env: str, dev: bool) -> None:
    monkeypatch.setenv("APP_ENV", app_env)
    client = TestClient(create_app())
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert client.get(path).status_code == (200 if dev else 404)
    preflight = client.options("/health", headers={
        "Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET",
        "Access-Control-Request-Headers": "x-dev-role"})
    assert preflight.status_code == (200 if dev else 400)
