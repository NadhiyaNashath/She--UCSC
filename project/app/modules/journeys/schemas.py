"""Owner A: journey planner, live journey, share-session and tracking contracts.

Coordinates are always ``{"lat": .., "lng": ..}`` (shared Coordinates). OSRM's
lng,lat order and GeoJSON arrays never cross this API.
"""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import Field

from app.modules.journeys.reasoning import ReasonCode
from app.modules.journeys.routing import ExtraTime
from app.shared.schemas.common import Coordinates, CountryRegion, SharedModel, TravelMode
from app.shared.schemas.hotspots import EvidenceLevel, TimePeriodFilter

Language = Literal["en", "si", "ta"]
RouteRole = Literal["fastest", "lower-exposure", "alternative", "avoids-all"]
Label = Annotated[str, Field(max_length=80)]


class JourneyScope(CountryRegion):
    """Every journey record keeps its geographic scope."""

    country: str = Field(default="lk", pattern=r"^[a-z]{2}$")
    region: str = Field(default="lk", min_length=1, max_length=64)


# --- planner -----------------------------------------------------------------------------------

class SearchPlacesRequest(JourneyScope):
    query: str = Field(min_length=1, max_length=200)
    limit: int = Field(default=6, ge=1, le=8)
    lang: Language = "en"


class Place(SharedModel):
    """A public place name. Carries no report data."""

    id: str
    name: str
    # Area line under the name, as in a familiar map app.
    context: str
    location: Coordinates
    # Shown with the result when its provider requires it (the backup search).
    attribution: str | None = None


class SearchPlacesResponse(SharedModel):
    places: list[Place]


class RoutesRequest(JourneyScope):
    origin: Coordinates = Field(alias="from")
    destination: Coordinates = Field(alias="to")
    mode: TravelMode
    # The app defaults this to the period the traveller is in now.
    time_period: TimePeriodFilter = "all"
    # How much longer the traveller will accept to pass fewer reported areas.
    # What each choice means in minutes depends on the trip (routing.py).
    extra_time: ExtraTime = "default"
    # The viewer's language: Route Risk drafts and Integrity audits in it.
    # Must be one of the country's enabled languages.
    language: Language = "en"


class HelpPointOption(SharedModel):
    """A police station near the route, for the map. Public OpenStreetMap data."""

    kind: Literal["police"] = "police"
    # Null when OpenStreetMap has no name for it.
    name: str | None = None
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    metres_from_route: int = Field(ge=0)
    km_from_start: float = Field(ge=0)


# The times of day reports are counted for (TimePeriodFilter without "all" and "unknown").
TimeOfDay = Literal["morning", "afternoon", "evening", "night", "late_night"]


class RouteOption(SharedModel):
    id: str
    role: RouteRole
    time_minutes: float = Field(ge=0)
    distance_km: float = Field(ge=0)
    # Relative to the fastest route; 0 for the fastest route itself.
    extra_minutes: float = Field(ge=0)
    # Number of reported areas the route enters (the number worth saying aloud).
    exposure_count: int = Field(ge=0)
    # Relative proximity to reported areas, 0-100. Not a safety score.
    exposure_score: float = Field(ge=0, le=100)
    # How far the route runs inside reported areas.
    area_distance_km: float = Field(default=0, ge=0)
    recommended: bool
    reasoning: str
    geometry: list[Coordinates] = Field(min_length=2)
    incident_categories: list[str] = Field(max_length=3)
    safety_concerns: list[str] = Field(max_length=3)
    # Police stations within reach of the route, in the order they are passed.
    help_points: list[HelpPointOption] = Field(default_factory=list, max_length=30)
    # Reports in the areas this route enters, counted per time of day. Set only
    # when every route is exposed, so she can weigh travelling at another time.
    # A time with too few reports to form an area counts 0 here.
    reports_by_time: dict[TimeOfDay, int] | None = None


class ExtraTimeLimits(SharedModel):
    """The extra minutes each limited choice allows on this trip."""

    default: int = Field(ge=0)
    more: int = Field(ge=0)


class HiddenRouteNotice(SharedModel):
    """A route passing fewer reported areas exists beyond the chosen extra time."""

    extra_minutes: int = Field(ge=1)
    # The smallest choice that shows it.
    extra_time: ExtraTime


class AdviceTicket(SharedModel):
    """Route Risk advice runs in the background; poll /journeys/routes/{case_id}/advice."""

    case_id: str
    status: Literal["pending", "unavailable"]


class RoutesResponse(JourneyScope):
    mode: TravelMode
    time_period: TimePeriodFilter
    routes: list[RouteOption] = Field(min_length=1, max_length=4)
    # Null when no route lowers exposure enough for the detour: a valid answer.
    recommended_route_id: str | None
    # Always set: the least-exposed option compared, even when not recommended.
    lowest_exposure_route_id: str | None
    # An offered route entering no avoidable reported area.
    clear_route_id: str | None
    origin_in_reported_area: bool
    destination_in_reported_area: bool
    evidence_level: EvidenceLevel
    # False: OSRM was unreachable and the geometry is approximate lines.
    uses_street_network: bool
    pedestrian_profile_available: bool
    # Hotspot data could not be read: routes are compared on time alone, and say so.
    hotspot_data_available: bool
    reason_codes: list[ReasonCode]
    # Deterministic English explanation from tool output; the app renders
    # reason_codes in the viewer's language.
    reasoning: str
    advice: AdviceTicket
    extra_time: ExtraTime = "default"
    extra_time_limits: ExtraTimeLimits | None = None
    hidden_route: HiddenRouteNotice | None = None
    # Every route that may be suggested enters an avoidable reported area, and no
    # route avoiding them is shown or needs more extra time. Areas around the
    # start or destination are not counted: no route can avoid them.
    all_routes_exposed: bool = False


class RouteAdviceResponse(SharedModel):
    case_id: str
    status: Literal["pending", "ready", "unavailable"]
    # In the language the routes were requested in. AI output, always
    # labelled as an estimate (rule 8.6).
    advice: str | None = None
    language: Language = "en"
    # Integrity's assessment of the reported areas near the journey.
    evidence_quality: Literal["insufficient", "limited", "sufficient"] | None = None
    # route_risk_agent: drafted by Route Risk and passed the Integrity audit.
    # template: no audited AI draft, so text built from tool output is used.
    source: Literal["route_risk_agent", "template"] | None = None
    # Why it is a template: only one route, nothing reported on any, the model
    # could not be reached, or its draft did not pass. None when no model is on.
    fallback_reason: Literal["single_route", "nothing_reported", "ai_unavailable", "check_failed"] | None = None
    # The route recommended with this advice, and who chose it: the model, or
    # the rules (no model, or its draft did not pass).
    recommended_route_id: str | None = None
    picked_by: Literal["ai", "rules"] | None = None
    estimate: Literal[True] = True


class ExposureScore(SharedModel):
    """Tool output of score_route_exposure."""

    exposure_count: int = Field(default=0, ge=0)
    exposure_score: float = Field(default=0, ge=0, le=100)


# --- live journey and sharing ------------------------------------------------------------------

class StartJourneyRequest(JourneyScope):
    route_id: str = Field(min_length=1, max_length=64)
    mode: TravelMode
    destination: Coordinates
    destination_label: Label = ""
    # The chosen route, so a contact sees the path and not only a moving dot.
    geometry: list[Coordinates] = Field(min_length=2, max_length=2000)
    eta_minutes: float = Field(ge=0, le=1440)


class LocationRequest(SharedModel):
    location: Coordinates
    # Reported GPS accuracy, shown to the contact so a wide fix is not read as precise.
    accuracy_m: float | None = Field(default=None, ge=0, le=10_000)
    # False once the traveller chose to keep sharing after an arrival.
    detect_arrival: bool = True


class ArrivalRequest(SharedModel):
    # True: "yes, I've arrived" ends the sharing. False: keep sharing.
    confirmed: bool


class JourneyResponse(JourneyScope):
    id: str
    status: Literal["active", "arrived", "stopped"]
    started_at: datetime
    expires_at: datetime
    # True only while a share session is live. Positions are stored only then.
    sharing: bool
    share_expires_at: datetime | None = None
    # Still travelling well past the expected arrival (see service.overdue_at).
    overdue: bool = False


class ShareSessionRequest(SharedModel):
    journey_id: str = Field(min_length=1, max_length=64)
    # Default: the journey's expected time plus an hour. Always bounded, so a
    # kept link cannot watch indefinitely.
    expires_minutes: int | None = Field(default=None, ge=5, le=720)


class ShareSessionResponse(SharedModel):
    """Returned once, to the traveller. The raw token is never stored server side."""

    id: str
    journey_id: str
    token: str
    tracking_url: str
    expires_at: datetime


class ShareStopResponse(SharedModel):
    id: str
    status: Literal["stopped"] = "stopped"


class TrackingResponse(SharedModel):
    """What an emergency contact holding the link may see. No account, no report."""

    # arrived: at the destination, not yet confirmed (position still shown).
    # confirmed: the traveller said so; no position is shown.
    status: Literal["active", "arrived", "confirmed"]
    # Arrived a while ago and still unanswered, or overdue: the contact may want to call.
    call_suggested: bool = False
    # Still travelling well past the expected arrival, without having arrived.
    overdue: bool = False
    mode: TravelMode
    destination: Coordinates
    destination_label: str
    geometry: list[Coordinates]
    eta_minutes: float
    position: Coordinates | None
    accuracy_m: float | None
    updated_at: datetime | None
    expires_at: datetime


# --- country config for the planner -------------------------------------------------------------

class MapBounds(SharedModel):
    south: float
    west: float
    north: float
    east: float


class JourneyMapRegion(SharedModel):
    bounding_box: MapBounds
    default_centre: Coordinates
    default_zoom: int


class JourneyConfigResponse(SharedModel):
    """What the planner reads at start-up, straight from the country record, so
    the same app shows any configured country without a code change."""

    country: str
    map_region: JourneyMapRegion
    enabled_travel_modes: list[TravelMode]
    enabled_languages: list[str]
    default_language: str
