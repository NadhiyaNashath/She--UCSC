"""Owner A: journeys-module settings. Every setting is listed in .env.example with its default; secrets are left blank."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.config import PROJECT_DIR
from app.shared.schemas.common import TravelMode


class JourneySettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=PROJECT_DIR / ".env", extra="ignore", env_ignore_empty=True)

    # One OSRM instance per routing region (country record `routing_region`).
    # The public demo server serves only the car profile; see routing.py.
    osrm_base_url: str = "https://router.project-osrm.org"
    # Set true only for a self-hosted OSRM that actually runs the foot profile.
    osrm_foot_profile_available: bool = False
    # Self-hosted instances per routing region and travel mode, as JSON:
    # {"lk": {"drive": "http://localhost:5100", "walk": "http://localhost:5101"}}
    # (see infra/osrm). A region or mode not listed uses osrm_base_url.
    osrm_regions: dict[str, dict[TravelMode, str]] = Field(default_factory=dict)
    osrm_timeout_seconds: float = Field(default=6.0, gt=0, le=30)
    photon_base_url: str = "https://photon.komoot.io"
    photon_timeout_seconds: float = Field(default=5.0, gt=0, le=30)
    # Backup place search, used only when Photon cannot be reached. Free plan:
    # 3,000 requests a day, with attribution. Backend only; never on the device.
    geoapify_api_key: SecretStr | None = None
    geoapify_base_url: str = "https://api.geoapify.com"
    # Public origin the emergency contact opens, e.g. https://api.example.lk.
    # Empty means "the origin this request came in on" (fine for a LAN demo).
    tracking_page_base_url: str = ""
    # Requests one address may make in a minute to the endpoints open without an
    # account. Place search is typed into, so it is allowed more.
    route_requests_per_minute: int = Field(default=20, ge=1, le=600)
    place_search_requests_per_minute: int = Field(default=60, ge=1, le=600)
    # "memory" keeps journeys, shares and route advice in-process even when
    # Supabase is configured, so the rest of the app (signup, contacts) can use
    # Supabase before the journeys tables exist. Honoured only in APP_ENV=dev|test.
    journey_store: Literal["auto", "memory"] = "auto"
    # A link lasts the journey's expected time plus this, within the maximum.
    share_buffer_minutes: int = Field(default=60, ge=5, le=240)
    share_max_minutes: int = Field(default=240, ge=5, le=720)
    # A journey nobody stopped is ended automatically after this long.
    journey_max_hours: int = Field(default=6, ge=1, le=24)
    # How often expired positions, journeys and advice are deleted.
    journey_purge_minutes: int = Field(default=5, ge=1, le=1440)
    # Route advice keeps its case record and trace this long, for evaluation
    # and replay. They hold aggregates only: no coordinates, no identity. The
    # app can still only fetch an advice for its first hour.
    route_trace_retention_days: int = Field(default=30, ge=1, le=365)
    # Route Risk drafts with a Groq-hosted model only when explicitly enabled;
    # otherwise it drafts deterministically from the tool output.
    route_advice_llm_enabled: bool = False
    route_advice_model: str = "openai/gpt-oss-20b"
    # Integrity adds a model faithfulness check after its deterministic route
    # audit only when explicitly enabled. It can reject, never approve.
    route_audit_llm_enabled: bool = False


def require_tracking_page_base_url(app_env: str) -> None:
    """Outside dev the share link's address must be set: a request's own Host
    header must not decide where an emergency contact is sent."""
    if app_env not in ("dev", "test") and not get_journey_settings().tracking_page_base_url.strip():
        raise RuntimeError("TRACKING_PAGE_BASE_URL must be set outside APP_ENV=dev")


@lru_cache
def get_journey_settings() -> JourneySettings:
    return JourneySettings()
