"""SafeStep's user-scoped contact storage, protected by Supabase RLS."""

from uuid import UUID

import httpx
from fastapi import HTTPException

from app.modules.emergency_contacts.schemas import ContactInput, EmergencyContact

UNAVAILABLE = "Emergency contact storage is unavailable."
NOT_FOUND = "Emergency contact not found."


class EmergencyContactService:
    def __init__(self, client: httpx.AsyncClient, owner: UUID):
        self.client = client
        self.owner = owner

    async def _request(self, method: str, path: str, **kwargs) -> list[EmergencyContact]:
        try:
            response = await self.client.request(method, path, **kwargs)
            if path == "rpc/add_emergency_contact" and response.status_code == 409:
                raise HTTPException(409, "You can save up to five emergency contacts.")
            response.raise_for_status()
            rows = response.json()
            if not response.is_success or not isinstance(rows, list):
                raise ValueError
            contacts = []
            for row in rows:
                if UUID(row["user_id"]) != self.owner:
                    raise ValueError
                contacts.append(EmergencyContact.model_validate(
                    {key: row[key] for key in ("id", "name", "phone", "relationship", "slot")}
                ))
            return contacts
        except (httpx.HTTPError, ValueError, TypeError, KeyError, AttributeError):
            raise HTTPException(503, UNAVAILABLE) from None

    async def list(self) -> list[EmergencyContact]:
        contacts = await self._request("GET", "emergency_contacts", params={
            "user_id": f"eq.{self.owner}", "order": "slot.asc", "limit": "5",
        })
        if (len(contacts) > 5
                or len({c.id for c in contacts}) != len(contacts)
                or len({c.slot for c in contacts}) != len(contacts)
                or (contacts and not any(c.slot == 0 for c in contacts))):
            raise HTTPException(503, UNAVAILABLE)
        return sorted(contacts, key=lambda contact: contact.slot)

    async def add(self, contact: ContactInput) -> EmergencyContact:
        contacts = await self._request("POST", "rpc/add_emergency_contact", json={
            "p_name": contact.name, "p_phone": contact.phone,
            "p_relationship": contact.relationship,
        })
        if len(contacts) != 1:
            raise HTTPException(503, UNAVAILABLE)
        return contacts[0]

    async def _change(self, function: str, contact_id: UUID, **values) -> EmergencyContact:
        """Run one owner-checked change; no row means the caller has no such contact."""
        contacts = await self._request("POST", f"rpc/{function}",
                                       json={"p_id": str(contact_id), **values})
        if not contacts:
            raise HTTPException(404, NOT_FOUND)
        if len(contacts) != 1 or contacts[0].id != contact_id:
            raise HTTPException(503, UNAVAILABLE)
        return contacts[0]

    async def update(self, contact_id: UUID, contact: ContactInput) -> EmergencyContact:
        return await self._change(
            "update_emergency_contact", contact_id, p_name=contact.name,
            p_phone=contact.phone, p_relationship=contact.relationship,
        )

    async def remove(self, contact_id: UUID) -> None:
        await self._change("remove_emergency_contact", contact_id)

    async def make_primary(self, contact_id: UUID) -> None:
        await self._change("make_primary_emergency_contact", contact_id)
