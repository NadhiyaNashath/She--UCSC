"""Authenticated add/list endpoints for the existing contact form."""

from typing import Annotated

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
