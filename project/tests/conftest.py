"""Explicit fictional hashing secret for tests; never a production fallback."""

import httpx
import pytest


@pytest.fixture(autouse=True)
def owner_a_offline(monkeypatch):
    """Owner A: no test may reach OSRM/Photon. Unrouted calls get 503 (-> fallbacks).

    Tests that need provider answers replace these transports themselves.
    """
    from app.modules.hotspots import area_names
    from app.modules.journeys import places, routing
    from app.modules.journeys.config import get_journey_settings
    from app.modules.journeys.store import memory_store

    offline = httpx.MockTransport(lambda request: httpx.Response(503))
    for module in (routing, places, area_names):
        monkeypatch.setattr(module, "transport", offline)
    get_journey_settings.cache_clear()
    memory_store.clear()
    yield
    get_journey_settings.cache_clear()
    memory_store.clear()


@pytest.fixture(autouse=True)
def test_nic_pepper(monkeypatch):
    monkeypatch.setenv("NIC_HASH_PEPPER", "fictional-test-pepper-never-use-in-production")
    monkeypatch.setenv("REPORT_OWNER_PEPPER", "fictional-report-owner-pepper-not-for-production")
