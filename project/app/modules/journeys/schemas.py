"""Owner A: journey, route, place, and sharing API contracts."""

from typing import Literal

from pydantic import Field

from app.shared.schemas.common import Coordinates, CountryRegion, StubResponse, TravelMode


class JourneyScope(CountryRegion):
    """Development defaults; all future journey tables retain geographic scope."""

    country: str = Field(default="lk", pattern=r"^[a-z]{2}$")
    region: str = "stub-region"


class SearchPlacesRequest(JourneyScope):
    query: str = Field(min_length=1, max_length=200)


class Place(JourneyScope, StubResponse):
    id: str = "stub-place"
    name: str = "STUB: Fictional Place"
    location: Coordinates = Field(default_factory=lambda: Coordinates(lat=7.87, lng=80.77))


class SearchPlacesResponse(StubResponse):
    places: list[Place]


class RoutesRequest(JourneyScope):
    origin: Coordinates = Field(alias="from")
    destination: Coordinates = Field(alias="to")
    mode: TravelMode


class RouteOption(JourneyScope, StubResponse):
    id: str
    time_minutes: float = Field(ge=0)
    distance_km: float = Field(ge=0)
    exposure_count: int = Field(ge=0)
    recommended: bool
    reasoning: str


class RoutesResponse(StubResponse):
    routes: list[RouteOption]


class ExposureScore(StubResponse):
    """Tool output only; zero is fictional and does not indicate measured exposure."""

    exposure_count: int = Field(default=0, ge=0)
    reasoning: str = "STUB: lowest reported exposure; not enough data. No scoring performed."


class StartJourneyRequest(JourneyScope):
    route_id: str = Field(min_length=1)


class LocationRequest(JourneyScope):
    location: Coordinates


class JourneyResponse(JourneyScope, StubResponse):
    id: str
    status: Literal["stub_started", "stub_location_received", "stub_stopped"]
    message: str = "STUB: acknowledgement only; no journey or location is stored."


class ShareSessionRequest(JourneyScope):
    journey_id: str = Field(min_length=1)


class ShareSessionResponse(JourneyScope, StubResponse):
    token: str = "stub-token-not-valid-for-access"
    message: str = "STUB: no share session is created."


class TrackingResponse(JourneyScope, StubResponse):
    journey_id: str = "stub-journey"
    status: Literal["stub_tracking_unavailable"] = "stub_tracking_unavailable"
    message: str = "STUB: fixed fictional response; no token lookup or live location."
