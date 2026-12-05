"""Authenticated contact endpoints for the account screen."""

from typing import Annotated
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute

from app.core.auth import CurrentUser, get_current_user
from app.core.db import get_user_rest_client
from app.modules.emergency_contacts.schemas import ContactInput, EmergencyContact
from app.modules.emergency_contacts.service import EmergencyContactService


class PrivateContactRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def private_handler(request: Request):
            request.state.exclude_body_logging = True
            try:
                response = await handler(request)
            except RequestValidationError:
                raise HTTPException(422, "Check the contact name and phone number.",
                                    headers={"Cache-Control": "no-store"}) from None
            except HTTPException as error:
                error.headers = {**(error.headers or {}), "Cache-Control": "no-store"}
                raise
            response.headers["Cache-Control"] = "no-store"
            return response

        return private_handler


router = APIRouter(prefix="/emergency-contacts", tags=["emergency contacts"],
                   route_class=PrivateContactRoute)


def get_contact_service(
    user: Annotated[CurrentUser, Depends(get_current_user)],
    client: Annotated[httpx.AsyncClient, Depends(get_user_rest_client)],
) -> EmergencyContactService:
    return EmergencyContactService(client, user.id)


Service = Annotated[EmergencyContactService, Depends(get_contact_service)]


@router.get("", response_model=list[EmergencyContact], response_model_exclude_none=True)
async def list_contacts(service: Service):
    return await service.list()


@router.post("", status_code=201, response_model=EmergencyContact, response_model_exclude_none=True)
async def add_contact(request: ContactInput, service: Service):
    return await service.add(request)


@router.patch("/{contact_id}", response_model=EmergencyContact, response_model_exclude_none=True)
async def update_contact(contact_id: UUID, request: ContactInput, service: Service):
    return await service.update(contact_id, request)


@router.delete("/{contact_id}", status_code=204)
async def remove_contact(contact_id: UUID, service: Service):
    await service.remove(contact_id)


@router.post("/{contact_id}/primary", status_code=204)
async def make_primary_contact(contact_id: UUID, service: Service):
    await service.make_primary(contact_id)
