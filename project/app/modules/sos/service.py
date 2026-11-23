"""Owner B: stateless SOS event and police-lookup placeholders."""

from app.core.countries import get_country
from app.modules.sos.schemas import (
    EmergencyNumbersResponse, NearbyPoliceResponse, PoliceStation, SosEvent, TriggerRequest,
)


def trigger(payload: TriggerRequest) -> SosEvent:
    return SosEvent(country=payload.country, region=payload.region)


def nearby_police(country: str, region: str) -> NearbyPoliceResponse:
    return NearbyPoliceResponse(stations=[PoliceStation(country=country, region=region)])


def emergency_numbers(country: str) -> EmergencyNumbersResponse:
    config = get_country(country)
    return EmergencyNumbersResponse(country=config.code, emergency_numbers=config.emergency_numbers)
