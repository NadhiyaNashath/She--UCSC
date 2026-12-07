"""Owner A: journey planner, live journey and location sharing.

Synchronous work here is deterministic tools only (place search, OSRM routes,
exposure scoring, the fixed reasoning template). The Route Risk agent and its
Integrity audit never run inside a request: they are scheduled as a background
job and the app polls for the result.
"""

import asyncio
import hashlib
import logging
import math
import secrets
import uuid
from dataclasses import replace
from datetime import UTC, datetime, timedelta

from fastapi import BackgroundTasks, HTTPException, status

from app.core.auth import CurrentUser
from app.core.countries import get_country
from app.modules.journeys import help_points, places, routing
from app.modules.journeys.config import get_journey_settings
from app.modules.journeys.reasoning import explain, name_route, rules_pick
from app.modules.journeys.schemas import (
    AdviceTicket, ArrivalRequest, ExposureScore, ExtraTimeLimits, HiddenRouteNotice, JourneyConfigResponse, JourneyMapRegion, JourneyResponse, LocationRequest,
    HelpPointOption, MapBounds, Place, RouteAdviceResponse, RouteOption,
    RoutesRequest, RoutesResponse, SearchPlacesRequest, SearchPlacesResponse, ShareSessionRequest,
    ShareSessionResponse, ShareStopResponse, StartJourneyRequest, TimeOfDay, TrackingResponse,
)
from app.modules.journeys.store import (
    AdviceRecord, JourneyRecord, ShareRecord, StoreUnavailable, get_store,
)
from app.shared.schemas.case_record import (
    CorridorArea, HelpPointFact, RouteAreaFact, RouteContext, RouteToolOutput,
)
from app.shared.schemas.common import Coordinates
from app.shared.schemas.hotspots import EvidenceLevel, HotspotArea, HotspotQuery, HotspotSource

logger = logging.getLogger("safestep.journeys")

# A journey ending this close to its destination is marked arrived.
ARRIVAL_RADIUS_M = 30.0
# Arrival ends the sharing, so a rough fix must not claim it.
MAX_ARRIVAL_ACCURACY_M = 30.0
# The areas kept per route for the route agent, those with the most reports first.
MAX_ROUTE_AREAS = 60
# Police stations listed to the agents per route (the count covers all), and drawn on the map.
MAX_HELP_FACTS = 8
MAX_HELP_ON_MAP = 30
# Areas are looked for this far around the journey's bounding box (degrees).
HOTSPOT_MARGIN_DEG = 0.03
ADVICE_TTL = timedelta(hours=1)
# After an unanswered arrival the link keeps showing the position this long.
UNCONFIRMED_WINDOW = timedelta(minutes=60)
# How long a contact can still see "confirmed arrived" (without any position).
CONFIRMED_WINDOW = timedelta(minutes=30)
# When an unanswered arrival is worth a phone call.
CALL_SUGGESTED_AFTER = timedelta(minutes=3)
# Not arrived by the expected time plus this share of it (at least the minimum):
# overdue. Generous, because walking times can be estimates.
OVERDUE_SHARE = 0.5
OVERDUE_MIN = timedelta(minutes=15)
# The times of day the routes are recounted for when every route is exposed.
TIMES_OF_DAY: tuple[TimeOfDay, ...] = ("morning", "afternoon", "evening", "night", "late_night")

_NOT_FOUND = "Journey not found"
_NOT_SHARED = "This journey is not being shared"


def _now() -> datetime:
    return datetime.now(UTC)


def _point(c: Coordinates) -> tuple[float, float]:
    return (c.lat, c.lng)


def _coords(points: list[tuple[float, float]]) -> list[Coordinates]:
    return [Coordinates(lat=round(lat, 6), lng=round(lng, 6)) for lat, lng in points]


def _unavailable() -> HTTPException:
    return HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Journey service is unavailable")


# --- tools --------------------------------------------------------------------------------------

def score_route_exposure(route: list[Coordinates], hotspots: list[HotspotArea]) -> ExposureScore:
    """Deterministic tool: exposure of one route against published areas."""
    score, passed = routing.score_route([_point(c) for c in route], hotspots)
    return ExposureScore(exposure_count=len(passed), exposure_score=score)


# --- planner ------------------------------------------------------------------------------------

def journey_config(country_code: str) -> JourneyConfigResponse:
    try:
        country = get_country(country_code)
    except KeyError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Country not configured") from None
    region = country.map_region
    return JourneyConfigResponse(
        country=country.code,
        map_region=JourneyMapRegion(
            bounding_box=MapBounds(**region.bounding_box.model_dump()),
            default_centre=region.default_centre, default_zoom=region.default_zoom,
        ),
        enabled_travel_modes=country.enabled_travel_modes,
        enabled_languages=country.enabled_languages,
        default_language=country.default_language,
    )


async def search_places(payload: SearchPlacesRequest) -> SearchPlacesResponse:
    try:
        country = get_country(payload.country)
    except KeyError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Country not configured") from None
    try:
        found = await places.search_places(payload.query, payload.limit, country, payload.lang)
    except places.PlaceLookupError:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Place search is unavailable") from None
    return SearchPlacesResponse(places=[Place.model_validate(p) for p in found])


async def _areas(payload: RoutesRequest, source: HotspotSource | None) -> list[HotspotArea] | None:
    """Published areas around the journey, or None when they cannot be read."""
    if source is None:
        return None
    lats, lngs = (payload.origin.lat, payload.destination.lat), (payload.origin.lng, payload.destination.lng)
    query = HotspotQuery(
        country=payload.country, region=None,
        south=max(-90, min(lats) - HOTSPOT_MARGIN_DEG), north=min(90, max(lats) + HOTSPOT_MARGIN_DEG),
        west=max(-180, min(lngs) - HOTSPOT_MARGIN_DEG), east=min(180, max(lngs) + HOTSPOT_MARGIN_DEG),
        time_period=payload.time_period,
    )
    try:
        return await source(query)
    except Exception:
        return None


async def _reports_by_time(payload: RoutesRequest, source: HotspotSource | None,
                           routes: list[routing.ScoredRoute]) -> dict[str, dict[TimeOfDay, int]]:
    """Reports in the areas each route enters, for every time of day.

    Each time's areas are read like the journey's own, so a time whose reports
    are too few to form an area counts 0. Empty when any time cannot be read:
    a partial picture would point to a time that only looks quieter.
    """
    found = await asyncio.gather(*(_areas(payload.model_copy(update={"time_period": period}), source)
                                   for period in TIMES_OF_DAY))
    if any(areas is None for areas in found):
        return {}
    return {route.id: {period: sum(a.report_count for a in routing.score_route(route.geometry, areas or [])[1])
                       for period, areas in zip(TIMES_OF_DAY, found, strict=True)}
            for route in routes}


def _evidence(areas: list[HotspotArea]) -> EvidenceLevel:
    if not areas:
        return "insufficient"
    return "moderate" if any(a.report_count >= 6 and a.weight >= 0.6 for a in areas) else "limited"


async def plan_routes(payload: RoutesRequest, source: HotspotSource | None,
                      background_tasks: BackgroundTasks, *, signed_in: bool) -> RoutesResponse:
    try:
        country = get_country(payload.country)
    except KeyError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Country not configured") from None
    if payload.mode not in country.enabled_travel_modes:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Travel mode not enabled for this country")
    if payload.language not in country.enabled_languages:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Language not enabled for this country")
    start, end = _point(payload.origin), _point(payload.destination)
    found = await _areas(payload, source)
    areas = found or []

    # An area around the start or destination cannot be routed away from, so it
    # is excluded from what a route is expected to avoid, and stated instead.
    at_origin, at_destination = routing.areas_containing(start, areas), routing.areas_containing(end, areas)
    unavoidable = {a.id for a in at_origin + at_destination}
    avoidable = [a for a in areas if a.id not in unavoidable]

    # The OSRM instance for this country's routing region, or the shared one when
    # that cannot answer (a self-hosted router that is not running).
    region = country.routing_region
    candidates = await routing.fetch_candidates(start, end, payload.mode, region)
    if not candidates and routing.router_for(region, payload.mode) != routing.router_for(
            routing.SHARED_REGION, payload.mode):
        logger.warning("regional router unavailable, using the shared one", extra={"job_name": "routing"})
        region = routing.SHARED_REGION
        candidates = await routing.fetch_candidates(start, end, payload.mode, region)
    router = routing.router_for(region, payload.mode)
    street_network = bool(candidates)
    if not candidates:
        candidates = routing.fallback_candidates(start, end)
    # Every candidate within the usual extra time runs through an area: ask the
    # street network for ways round it. The search is the same whatever extra time
    # was chosen, so accepting more never loses a shorter way round just because a
    # much longer route already avoids the areas.
    foot_profile = router.own_profile if payload.mode == "walk" else None
    near = routing.within_reach(candidates, payload.mode, street_network=street_network, foot_profile=foot_profile)
    if street_network and avoidable and all(routing.score_route(g, avoidable)[1] for g, _ in near):
        detours = await routing.find_detours(start, end, candidates, avoidable, payload.mode, region)
        candidates = routing.add_detours(candidates, detours, avoidable, payload.mode)
    def compare(extra_time: str) -> routing.Comparison:
        return routing.compare_routes(
            candidates, areas, payload.mode, avoidable=avoidable, street_network=street_network,
            extra_time=extra_time, foot_profile=foot_profile,
        )

    # Too few to choose from: look for other streets close to the direct line.
    # Judged on the usual extra time too, so every choice weighs the same routes.
    if street_network and len(compare("default").routes) < routing.SHOWN_CHOICES:
        candidates = await routing.add_nearby(start, end, candidates, payload.mode, region)
    comparison = compare(payload.extra_time)
    pedestrian = routing.router_for(region, "walk").own_profile
    evidence = _evidence(areas)
    codes, summary, per_route = explain(
        comparison, evidence=evidence, any_areas=bool(areas), origin_in_area=bool(at_origin),
        destination_in_area=bool(at_destination), street_network=street_network,
        walking_on_roads=payload.mode == "walk" and not pedestrian,
    )
    # Worked out here so the model never has to subtract (and never confuses
    # the distance inside areas with the distance saved).
    fastest_inside = next((round(r.inside_m / 1000, 1) for r in comparison.routes if r.extra_duration_s == 0), 0.0)
    # Police stations along each route: places to ask for help, not a measure of risk.
    help_near = {r.id: help_points.near_route(r.geometry, payload.country) for r in comparison.routes}
    tools = [RouteToolOutput(
        country=payload.country, region=payload.region, route_id=r.id, time_minutes=round(r.duration_s / 60, 1),
        distance_km=round(r.distance_m / 1000, 2), exposure_count=r.hotspots_passed,
        suggested=r.id == comparison.recommended_id, lowest_exposure=r.id == comparison.lowest_exposure_id,
        allowed=r.id in comparison.allowed_ids, extra_minutes=round(r.extra_duration_s / 60, 1),
        beyond_extra_time=r.beyond_extra_time,
        area_distance_km=round(r.inside_m / 1000, 1), reports_passed=r.reports_passed,
        area_km_less_than_fastest=round(fastest_inside - round(r.inside_m / 1000, 1), 1),
        newest_report_days_ago=r.newest_report_days, report_peak_times=r.peak_periods,
        incident_categories=r.incident_categories, safety_concerns=r.safety_concerns,
        areas=[RouteAreaFact(area=a.label, report_count=a.report_count,
                             incident_categories=a.incident_categories, safety_concerns=a.safety_concerns,
                             usual_time=a.usual_time, newest_report_days_ago=a.newest_report_days,
                             km_inside=round(a.inside_m / 1000, 1))
               for a in sorted(r.areas, key=lambda a: -a.report_count)[:MAX_ROUTE_AREAS]],
        police_nearby=len(help_near[r.id]),
        help_points=[HelpPointFact(name=h.point.name_in(payload.language), metres_from_route=h.metres_from_route,
                                   km_from_start=h.km_from_start) for h in help_near[r.id][:MAX_HELP_FACTS]],
    ) for r in comparison.routes]
    limits, hidden = comparison.extra_limits_s, comparison.hidden
    # Every route is exposed: how the same routes compare at other times of day.
    by_time = await _reports_by_time(payload, source, comparison.routes) if comparison.all_exposed else {}

    return RoutesResponse(
        country=payload.country, region=payload.region, mode=payload.mode, time_period=payload.time_period,
        routes=[RouteOption(
            id=r.id, role=r.role, time_minutes=round(r.duration_s / 60, 1), distance_km=round(r.distance_m / 1000, 2),
            extra_minutes=round(r.extra_duration_s / 60, 1), exposure_count=r.hotspots_passed,
            exposure_score=r.exposure_score, recommended=r.id == comparison.recommended_id,
            area_distance_km=round(r.inside_m / 1000, 1),
            reasoning=per_route[r.id], geometry=_coords(r.geometry),
            incident_categories=r.incident_categories, safety_concerns=r.safety_concerns,
            help_points=[HelpPointOption(
                name=h.point.name_in(payload.language), lat=round(h.point.lat, 6), lng=round(h.point.lng, 6),
                metres_from_route=h.metres_from_route, km_from_start=h.km_from_start,
            ) for h in help_near[r.id][:MAX_HELP_ON_MAP]],
            reports_by_time=by_time.get(r.id),
        ) for r in comparison.routes],
        recommended_route_id=comparison.recommended_id, lowest_exposure_route_id=comparison.lowest_exposure_id,
        clear_route_id=comparison.clear_id, origin_in_reported_area=bool(at_origin),
        destination_in_reported_area=bool(at_destination), evidence_level=evidence,
        uses_street_network=street_network, pedestrian_profile_available=pedestrian,
        hotspot_data_available=found is not None, reason_codes=codes, reasoning=summary,
        extra_time=payload.extra_time,
        extra_time_limits=ExtraTimeLimits(**{k: round(v / 60) for k, v in limits.items()}) if limits else None,
        hidden_route=HiddenRouteNotice(extra_minutes=max(1, round(hidden.extra_duration_s / 60)),
                                       extra_time=hidden.extra_time) if hidden else None,
        all_routes_exposed=comparison.all_exposed,
        advice=_schedule_advice(
            payload, tools, summary, background_tasks, signed_in=signed_in,
            # The traveller's situation and the area report-count lookup for
            # the route agents. Aggregates only: no coordinates, no identity.
            context=RouteContext(
                country=payload.country, region=payload.region, mode=payload.mode, time_period=payload.time_period,
                extra_time=payload.extra_time, language=payload.language,
                unavoidable_areas=len(unavoidable)),
            corridor=[CorridorArea(country=payload.country, region=payload.region, area_id=a.id,
                                   report_count=a.report_count, weight=a.weight, avoidable=a.id not in unavoidable)
                      for a in areas]),
    )


def _schedule_advice(payload: RoutesRequest, tools: list[RouteToolOutput], summary: str,
                     background_tasks: BackgroundTasks, *, signed_in: bool, context: RouteContext,
                     corridor: list[CorridorArea]) -> AdviceTicket:
    """Queue the Route Risk -> Integrity graph. Never runs inside this request."""
    from app.modules.journeys.jobs import run_route_advice

    case_id = str(uuid.uuid4())
    if not signed_in:
        # Anyone can plan a route, so nothing is stored and no model is called for them.
        return AdviceTicket(case_id=case_id, status="unavailable")
    now = _now()
    try:
        get_store().put_advice(AdviceRecord(
            case_id=case_id, country=payload.country, region=payload.region, status="pending",
            created_at=now, expires_at=now + timedelta(days=get_journey_settings().route_trace_retention_days), route_tools=[t.model_dump() for t in tools],
            summary=summary, context=context.model_dump(), corridor=[a.model_dump() for a in corridor],
        ))
    except StoreUnavailable:
        return AdviceTicket(case_id=case_id, status="unavailable")
    # TODO(owner D): move onto core.db.enqueue_job once it dispatches named jobs;
    # it currently accepts only the report_analysis stub.
    background_tasks.add_task(run_route_advice, case_id)
    return AdviceTicket(case_id=case_id, status="pending")


def _recommendation(record: AdviceRecord) -> tuple[str | None, str | None]:
    """The audited agent's pick; the rules' choice whenever its draft was not used."""
    if record.status != "ready":
        return None, None
    drafted = record.case_record.get("route_risk") or {}
    if record.source == "route_risk_agent" and drafted.get("recommended_route_id"):
        return drafted["recommended_route_id"], "ai" if drafted.get("by_model") else "rules"
    return rules_pick(record.route_tools), "rules"


def _fallback_reason(record: AdviceRecord) -> str | None:
    """Why the rules' text is shown instead of the model's; None when no model is switched on."""
    if record.status != "ready" or record.source != "template":
        return None
    if len(record.route_tools) == 1:
        return "single_route"
    if not any(row.get("exposure_count") for row in record.route_tools):
        return "nothing_reported"
    drafted = record.case_record.get("route_risk") or {}
    audit = record.case_record.get("integrity") or {}
    if drafted.get("model_failure") == "unavailable" or "audit_unavailable" in (audit.get("reasons") or []):
        return "ai_unavailable"
    return "check_failed" if drafted.get("by_model") or drafted.get("model_failure") else None


def route_advice(case_id: str) -> RouteAdviceResponse:
    try:
        record = get_store().get_advice(case_id)
    except StoreUnavailable:
        raise _unavailable() from None
    # The traveller's window is short; the row itself is kept for the trace.
    if record is None or min(record.expires_at, record.created_at + ADVICE_TTL) <= _now():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Route advice not found")
    language = record.context.get("language", "en")
    pick, picked_by = _recommendation(record)
    language = language if language in ("en", "si", "ta") else "en"
    advice = record.advice
    if advice and pick and record.source == "route_risk_agent":
        advice = name_route(advice, pick, language)
    return RouteAdviceResponse(case_id=case_id, status=record.status, advice=advice, source=record.source,
                               recommended_route_id=pick, picked_by=picked_by,
                               fallback_reason=_fallback_reason(record),
                               language=language,
                               evidence_quality=record.evidence_quality)


# --- live journey -------------------------------------------------------------------------------

def _owned(journey_id: str, user: CurrentUser) -> JourneyRecord:
    try:
        journey = get_store().get_journey(journey_id)
    except StoreUnavailable:
        raise _unavailable() from None
    # Missing and not-yours answer the same way.
    if journey is None or journey.user_id != str(user.id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, _NOT_FOUND)
    return journey


def _is_live(journey: JourneyRecord, now: datetime) -> bool:
    return journey.status != "stopped" and journey.expires_at > now


def overdue_at(journey: JourneyRecord) -> datetime:
    """When a journey not yet at its destination is overdue: the expected time
    plus half of it, and at least 15 minutes more. Counted from when it was
    saved, which is when sharing started, with the whole route's time."""
    expected = timedelta(minutes=journey.eta_minutes)
    return journey.started_at + expected + max(OVERDUE_MIN, expected * OVERDUE_SHARE)


def _overdue(journey: JourneyRecord, now: datetime) -> bool:
    return journey.status == "active" and now >= overdue_at(journey)


def _journey_response(journey: JourneyRecord, share: ShareRecord | None) -> JourneyResponse:
    return JourneyResponse(
        id=journey.id, country=journey.country, region=journey.region, status=journey.status,
        started_at=journey.started_at, expires_at=journey.expires_at, sharing=share is not None,
        share_expires_at=share.expires_at if share else None, overdue=_overdue(journey, _now()),
    )


def start(payload: StartJourneyRequest, user: CurrentUser) -> JourneyResponse:
    now = _now()
    journey = JourneyRecord(
        id=str(uuid.uuid4()), user_id=str(user.id), country=payload.country, region=payload.region,
        mode=payload.mode, status="active", destination=_point(payload.destination),
        destination_label=payload.destination_label.strip(), geometry=[_point(c) for c in payload.geometry],
        eta_minutes=payload.eta_minutes, started_at=now,
        expires_at=now + timedelta(hours=get_journey_settings().journey_max_hours),
    )
    try:
        get_store().create_journey(journey)
    except StoreUnavailable:
        raise _unavailable() from None
    return _journey_response(journey, None)


def location(journey_id: str, payload: LocationRequest, user: CurrentUser) -> JourneyResponse:
    """Update the shared position. Stored only while a share is live; never logged.

    Reaching the destination does not end the sharing: the traveller is asked.
    Unanswered, the link stays up for an hour and then stops.
    """
    journey, now = _owned(journey_id, user), _now()
    if not _is_live(journey, now):
        raise HTTPException(status.HTTP_409_CONFLICT, "Journey has ended")
    store = get_store()
    share = store.active_share(journey.id, now)
    if share is not None:
        store.set_share_position(share.id, _point(payload.location), payload.accuracy_m, now)
    precise = payload.accuracy_m is None or payload.accuracy_m <= MAX_ARRIVAL_ACCURACY_M
    if (payload.detect_arrival and journey.status == "active" and precise
            and routing.haversine_m(_point(payload.location), journey.destination) <= ARRIVAL_RADIUS_M):
        store.set_journey_status(journey.id, "arrived", None)
        journey = store.get_journey(journey.id) or journey
        if share is not None:
            store.set_share_expiry(share.id, min(share.expires_at, now + UNCONFIRMED_WINDOW))
            share = store.active_share(journey.id, now)
    return _journey_response(journey, share)


def arrival(journey_id: str, payload: ArrivalRequest, user: CurrentUser) -> JourneyResponse:
    """The traveller's answer to "you've arrived": confirm, or keep sharing."""
    journey, now = _owned(journey_id, user), _now()
    if not _is_live(journey, now):
        raise HTTPException(status.HTTP_409_CONFLICT, "Journey has ended")
    store = get_store()
    share = store.active_share(journey.id, now)
    if payload.confirmed:
        if share is None:
            store.delete_journey(journey.id)
            return _journey_response(replace(journey, status="stopped"), None)
        # The position goes now; the short notice carries no location.
        until = now + CONFIRMED_WINDOW
        store.end_share_on_arrival(share.id, until)
        store.set_journey_status(journey.id, "stopped", now)
        response = _journey_response(replace(journey, status="stopped"), None)
        return response.model_copy(update={"share_expires_at": until})
    store.set_journey_status(journey.id, "active", None)
    if share is not None:
        # Back to the lifetime the link had before the arrival shortened it.
        store.set_share_expiry(share.id, _share_expiry(journey, share.created_at, None))
        share = store.active_share(journey.id, now)
    return _journey_response(store.get_journey(journey.id) or journey, share)


def stop(journey_id: str, user: CurrentUser) -> JourneyResponse:
    """End the journey: it, its links and the shared position are deleted now."""
    journey = _owned(journey_id, user)
    get_store().delete_journey(journey.id)
    return _journey_response(replace(journey, status="stopped"), None)


# --- sharing ------------------------------------------------------------------------------------

def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _share_expiry(journey: JourneyRecord, created_at: datetime, requested_minutes: int | None) -> datetime:
    """Long enough for the whole journey, never past the maximum or the journey."""
    settings = get_journey_settings()
    minutes = requested_minutes or math.ceil(journey.eta_minutes) + settings.share_buffer_minutes
    return min(created_at + timedelta(minutes=min(minutes, settings.share_max_minutes)), journey.expires_at)


def create_share(payload: ShareSessionRequest, user: CurrentUser, request_base_url: str) -> ShareSessionResponse:
    journey, now = _owned(payload.journey_id, user), _now()
    if not _is_live(journey, now):
        raise HTTPException(status.HTTP_409_CONFLICT, "Journey has ended")
    settings = get_journey_settings()
    store = get_store()
    # One live link per journey: a new one replaces (and kills) the old one.
    store.revoke_shares(journey.id, now)
    token = secrets.token_urlsafe(32)
    share = ShareRecord(
        id=str(uuid.uuid4()), journey_id=journey.id, token_hash=_hash(token), country=journey.country,
        region=journey.region, created_at=now,
        expires_at=_share_expiry(journey, now, payload.expires_minutes),
    )
    store.create_share(share)
    base = (settings.tracking_page_base_url or request_base_url).rstrip("/")
    return ShareSessionResponse(id=share.id, journey_id=journey.id, token=token,
                                tracking_url=f"{base}/t/{token}", expires_at=share.expires_at)


def stop_share(share_id: str, user: CurrentUser) -> ShareStopResponse:
    try:
        share = get_store().get_share(share_id)
    except StoreUnavailable:
        raise _unavailable() from None
    if share is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, _NOT_SHARED)
    _owned(share.journey_id, user)
    # A journey is only saved to be shared, so nothing of it is kept.
    get_store().delete_journey(share.journey_id)
    return ShareStopResponse(id=share.id)


def track(token: str) -> TrackingResponse:
    """Public view for the link holder. Expired, stopped and unknown look identical."""
    if not 20 <= len(token) <= 128:
        raise HTTPException(status.HTTP_404_NOT_FOUND, _NOT_SHARED)
    now = _now()
    try:
        store = get_store()
        share = store.get_share_by_hash(_hash(token))
        journey = store.get_journey(share.journey_id) if share else None
    except StoreUnavailable:
        raise _unavailable() from None
    # A stopped journey with a live link is a confirmed arrival: stopping or
    # ending otherwise deletes the journey and its link altogether.
    if (share is None or journey is None or share.revoked_at is not None or share.expires_at <= now
            or journey.expires_at <= now):
        raise HTTPException(status.HTTP_404_NOT_FOUND, _NOT_SHARED)
    state = {"arrived": "arrived", "stopped": "confirmed"}.get(journey.status, "active")
    # An arrival shortens the link to an hour from then, which dates it.
    call = state == "arrived" and now - (share.expires_at - UNCONFIRMED_WINDOW) >= CALL_SUGGESTED_AFTER
    # Worked out here, not on her phone: a flat battery or a closed app must not hide it.
    late = state == "active" and _overdue(journey, now)
    return TrackingResponse(
        status=state, call_suggested=call or late, overdue=late, mode=journey.mode,
        destination=Coordinates(lat=journey.destination[0], lng=journey.destination[1]),
        destination_label=journey.destination_label, geometry=_coords(journey.geometry),
        eta_minutes=journey.eta_minutes,
        position=Coordinates(lat=share.position[0], lng=share.position[1])
        if share.position and state != "confirmed" else None,
        accuracy_m=share.accuracy_m, updated_at=share.position_at, expires_at=share.expires_at,
    )
