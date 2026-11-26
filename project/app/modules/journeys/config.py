"""Owner A: journeys-module settings. Names are listed in .env.example; values never are."""

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.config import PROJECT_DIR


class JourneySettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=PROJECT_DIR / ".env", extra="ignore", env_ignore_empty=True)

    # One OSRM instance per routing region (country record `routing_region`).
    # The public demo server serves only the car profile; see routing.py.
    osrm_base_url: str = "https://router.project-osrm.org"
    # Set true only for a self-hosted OSRM that actually runs the foot profile.
    osrm_foot_profile_available: bool = False
    osrm_timeout_seconds: float = Field(default=6.0, gt=0, le=30)
    photon_base_url: str = "https://photon.komoot.io"
    photon_timeout_seconds: float = Field(default=5.0, gt=0, le=30)
    # Public origin the emergency contact opens, e.g. https://api.example.lk.
    # Empty means "the origin this request came in on" (fine for a LAN demo).
    tracking_page_base_url: str = ""
    # "memory" keeps journeys, shares and route advice in-process even when
    # Supabase is configured, so the rest of the app (signup, contacts) can use
    # Supabase before the journeys tables exist. Honoured only in APP_ENV=dev|test.
    journey_store: Literal["auto", "memory"] = "auto"
    share_default_minutes: int = Field(default=30, ge=5, le=240)
    share_max_minutes: int = Field(default=240, ge=5, le=720)
    # A journey nobody stopped is ended automatically after this long.
    journey_max_hours: int = Field(default=6, ge=1, le=24)
    # Route Risk drafts with a Groq-hosted model only when explicitly enabled;
    # otherwise it drafts deterministically from the tool output.
    route_advice_llm_enabled: bool = False
    route_advice_model: str = "openai/gpt-oss-20b"
    # Integrity adds a model faithfulness check after its deterministic route
    # audit only when explicitly enabled. It can reject, never approve.
    route_audit_llm_enabled: bool = False


@lru_cache
def get_journey_settings() -> JourneySettings:
    return JourneySettings()
