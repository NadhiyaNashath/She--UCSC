"""Owner A: stateless journey and share-session placeholders; no routing calls."""

from app.modules.journeys.schemas import (
    ExposureScore, JourneyResponse, LocationRequest, RoutesRequest, RoutesResponse, RouteOption,
    SearchPlacesRequest, SearchPlacesResponse, Place, ShareSessionRequest,
    ShareSessionResponse, StartJourneyRequest, TrackingResponse,
)
from app.shared.schemas.common import Coordinates


def score_route_exposure(route: list[Coordinates], hotspots: list[Coordinates]) -> ExposureScore:
    """STUB: fixed tool result; no geometry, exposure calculation, or routing runs."""
    return ExposureScore()


def search_places(payload: SearchPlacesRequest) -> SearchPlacesResponse:
    return SearchPlacesResponse(places=[Place(country=payload.country, region=payload.region)])


def routes(payload: RoutesRequest) -> RoutesResponse:
    return RoutesResponse(routes=[RouteOption(
        id="stub-route", country=payload.country, region=payload.region,
        time_minutes=12, distance_km=1, exposure_count=0, recommended=True,
        reasoning="STUB: lowest reported exposure among fictional options; not enough data.",
    )])


def start(payload: StartJourneyRequest) -> JourneyResponse:
    return JourneyResponse(id="stub-journey", country=payload.country, region=payload.region, status="stub_started")


def location(journey_id: str, payload: LocationRequest) -> JourneyResponse:
    return JourneyResponse(id=journey_id, country=payload.country, region=payload.region, status="stub_location_received")


def stop(journey_id: str) -> JourneyResponse:
    return JourneyResponse(id=journey_id, status="stub_stopped")


def share(payload: ShareSessionRequest) -> ShareSessionResponse:
    return ShareSessionResponse(country=payload.country, region=payload.region)


def track(token: str) -> TrackingResponse:
    return TrackingResponse()
