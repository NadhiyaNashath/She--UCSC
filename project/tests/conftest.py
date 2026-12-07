"""Explicit fictional hashing secret for tests; never a production fallback."""

import httpx
import pytest


@pytest.fixture(autouse=True)
def owner_a_offline(monkeypatch):
    """Owner A: no test may reach OSRM/Photon. Unrouted calls get 503 (-> fallbacks).

    Tests that need provider answers replace these transports themselves.
    A developer's local ``.env`` with Supabase keys must not send journey or
    hotspot tests to a live database: they use the memory store and fixture.
    Nor may it switch the route agents' live model on.
    """
    from app.core import config
    from app.modules.hotspots import area_names, repository
    from app.modules.journeys import jobs, places, rate_limit, routing, store
    from app.modules.journeys.config import JourneySettings, get_journey_settings
    from app.modules.journeys.store import memory_store

    # Nor may anything in the journeys settings come from a developer's .env, such
    # as a real search key.
    monkeypatch.setitem(JourneySettings.model_config, "env_file", None)
    # Tests run as dev unless they say otherwise, and dev refuses to start beside a
    # hosted SUPABASE_URL such as the one in a developer's .env.
    monkeypatch.setenv("APP_ENV", "dev")
    monkeypatch.setenv("SUPABASE_URL", "http://localhost:54321")
    # Required to start outside APP_ENV=dev|test; share tests that need it empty remove it.
    monkeypatch.setenv("TRACKING_PAGE_BASE_URL", "https://api.example.invalid")
    places.reset()
    area_names.reset()
    jobs.reset()
    rate_limit.reset()
    monkeypatch.setenv("ROUTE_ADVICE_LLM_ENABLED", "false")
    monkeypatch.setenv("ROUTE_AUDIT_LLM_ENABLED", "false")
    offline = httpx.MockTransport(lambda request: httpx.Response(503))
    for module in (routing, places, area_names):
        monkeypatch.setattr(module, "transport", offline)
    real_settings = config.get_settings

    def without_database():
        return real_settings().model_copy(update={"supabase_url": None, "supabase_secret_key": None})

    for module in (store, repository):
        monkeypatch.setattr(module, "get_settings", without_database)
    get_journey_settings.cache_clear()
    memory_store.clear()
    yield
    get_journey_settings.cache_clear()
    memory_store.clear()


@pytest.fixture(autouse=True)
def test_nic_pepper(monkeypatch):
    monkeypatch.setenv("NIC_HASH_PEPPER", "fictional-test-pepper-never-use-in-production")
    monkeypatch.setenv("REPORT_OWNER_PEPPER", "fictional-report-owner-pepper-not-for-production")
    monkeypatch.setenv("REPORT_PURGE_ENABLED", "false")
    monkeypatch.setenv("REPORT_INTEGRITY_ENABLED", "false")
    monkeypatch.setenv("REPORT_RECURRENCE_ENABLED", "false")
    # Provider tests use MockTransport; keep their shared limiter fast.
    monkeypatch.setenv("GROQ_REQUESTS_PER_MINUTE", "600")
    monkeypatch.setenv("GROQ_BURST_CAPACITY", "20")
