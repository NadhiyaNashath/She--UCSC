"""SOS contact-call preparation; event and police lookup remain placeholders."""

from uuid import UUID

import httpx
from fastapi import HTTPException

from app.core.countries import get_country
from app.modules.sos.schemas import (
    EmergencyNumbersResponse, NearbyPoliceResponse, PoliceStation, SosCallTarget, SosEvent, TriggerRequest,
)


async def get_call_target(client: httpx.AsyncClient, owner: UUID, contact_id: UUID) -> SosCallTarget:
    """Resolve only an owned saved contact, without storing an SOS event or location."""
    headers = {"Cache-Control": "no-store"}
    try:
        response = await client.get("emergency_contacts", params={
            "id": f"eq.{contact_id}", "user_id": f"eq.{owner}",
            "select": "id,user_id,name,phone", "limit": "1",
        })
        response.raise_for_status()
        rows = response.json()
        if not response.is_success or not isinstance(rows, list):
            raise ValueError
        if not rows:
            raise HTTPException(404, "Emergency contact not found.", headers=headers)
        if len(rows) != 1:
            raise ValueError
        row = rows[0]
        if UUID(row["user_id"]) != owner or UUID(row["id"]) != contact_id:
            raise ValueError
        return SosCallTarget(contact_id=row["id"], name=row["name"], phone=row["phone"])
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
        raise HTTPException(503, "Emergency contact storage is unavailable.", headers=headers) from None


def trigger(payload: TriggerRequest) -> SosEvent:
    return SosEvent(country=payload.country, region=payload.region)


def nearby_police(country: str, region: str) -> NearbyPoliceResponse:
    return NearbyPoliceResponse(stations=[PoliceStation(country=country, region=region)])


def emergency_numbers(country: str) -> EmergencyNumbersResponse:
    config = get_country(country)
    return EmergencyNumbersResponse(country=config.code, emergency_numbers=config.emergency_numbers)
