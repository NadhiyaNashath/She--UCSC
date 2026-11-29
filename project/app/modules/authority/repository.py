"""Owner C: backend-only authority storage, matching migration 015_authority_console.sql.

Every read and write goes through a SQL function that checks the officer's jurisdiction itself, so a
missing filter here cannot widen access. Synchronous: call from a threadpool (plain `def` routes).
Never log case text, reasons, identities or database diagnostics.
"""

from datetime import datetime
import logging
from typing import Any
from uuid import UUID

from postgrest.exceptions import APIError
from pydantic import ValidationError

from app.core.auth import CurrentUser
from app.core.db import get_admin_client
from app.modules.authority.schemas import (
    ActionItem, ActionResult, AnonymousReporter, CaseDetail, CaseItem, DistrictTotal, SharedReporter,
)

logger = logging.getLogger("safestep.authority")

# Fixed messages raised by the 015 functions. Anything else is reported as unavailable.
DATABASE_ERRORS = frozenset({"no_jurisdiction", "outside_jurisdiction", "case_not_found", "case_closed",
                             "idempotency_conflict", "invalid_input"})
STATUS = {
    "no_jurisdiction": 403, "role_not_permitted": 403, "outside_jurisdiction": 403, "case_not_found": 404,
    "case_closed": 409, "idempotency_conflict": 409, "invalid_input": 422,
    "unavailable": 503, "identity_unavailable": 503,
}
CASE_HISTORY_LIMIT = 100


class AuthorityError(RuntimeError):
    """Internal fixed code. Never carries database text, which can quote report or reason content."""

    def __init__(self, code: str):
        self.code = code if code in STATUS else "unavailable"
        self.status_code = STATUS[self.code]
        super().__init__(self.code)


def _case(row: dict[str, Any]) -> dict[str, Any]:
    """Storage row (report_cases + report_analyses + report metadata) to the API shape."""
    kind = row.pop("location_kind")
    district, grid = row.pop("district_id"), row.pop("grid_id")
    latitude, longitude = row.pop("cell_latitude", None), row.pop("cell_longitude", None)
    if kind == "district":
        row["area"] = {"kind": "district", "district_id": district}
    elif kind == "coarse_point":
        # Missing centre fails validation (503) rather than silently dropping the case from the map.
        row["area"] = {"kind": "coarse_point", "grid_id": grid, "centre": {"lat": latitude, "lng": longitude}}
    else:
        row["area"] = None
    row["status"] = row.pop("state")
    row["escalated_at"] = row.pop("created_at")
    row["summary"] = row.pop("summary_en")
    # A case exists only once the analysis completed or failed; no row means it has not finished.
    row["analysis"] = row.pop("analysis_state") or "pending"
    confidence = row.get("confidence")
    row["confidence"] = float(confidence) if confidence is not None else None
    row["red_flags"] = row.get("red_flags") or []
    row["missing_details"] = row.get("missing_details") or []
    return row


def _action(row: dict[str, Any]) -> dict[str, Any]:
    row = dict(row)
    row["officer"] = row.pop("officer_email")
    return row


class AuthorityRepository:
    def __init__(self, user: CurrentUser, *, client=None):
        if not isinstance(user, CurrentUser) or user.role != "officer":
            raise AuthorityError("role_not_permitted")
        self._officer_id = str(user.id)
        self._officer_email = user.email
        # Created on first use, so validation failures make no network call.
        self._client = client

    def _db(self):
        if self._client is None:
            try:
                self._client = get_admin_client()
            except Exception:
                raise AuthorityError("unavailable") from None
        return self._client

    def _rpc(self, name: str, args: dict[str, Any]) -> Any:
        try:
            return self._db().rpc(name, {"p_officer_id": self._officer_id, **args}).execute().data
        except APIError as error:
            code = error.message if error.code == "P0001" and error.message in DATABASE_ERRORS else "unavailable"
            if code == "unavailable":
                logger.warning("authority_storage_unavailable")
            raise AuthorityError(code) from None
        except AuthorityError:
            raise
        except Exception:
            logger.warning("authority_storage_unavailable")
            raise AuthorityError("unavailable") from None

    @staticmethod
    def _rows(data: Any) -> list[dict[str, Any]]:
        if not isinstance(data, list) or not all(isinstance(row, dict) for row in data):
            raise AuthorityError("unavailable")
        return [dict(row) for row in data]

    @staticmethod
    def _page(after: tuple[datetime, UUID] | None) -> dict[str, str | None]:
        return {"p_after_time": after[0].isoformat(), "p_after_id": str(after[1])} if after else \
            {"p_after_time": None, "p_after_id": None}

    def list_cases(self, limit: int, after: tuple[datetime, UUID] | None, *,
                   everywhere: bool = False) -> list[CaseItem]:
        """Own regions, or with everywhere=True every region of the officer's countries (read-only outside)."""
        page = self._page(after)
        rows = self._rows(self._rpc("authority_list_cases", {
            "p_limit": limit, "p_after_created": page["p_after_time"], "p_after_id": page["p_after_id"],
            "p_everywhere": everywhere,
        }))
        try:
            return [CaseItem.model_validate(_case(row)) for row in rows]
        except ValidationError:
            raise AuthorityError("unavailable") from None

    def get_case(self, case_id: UUID) -> CaseDetail:
        rows = self._rows(self._rpc("authority_get_case", {"p_case_id": str(case_id)}))
        if not rows:
            raise AuthorityError("case_not_found")
        row = _case(rows[0])
        identity_user = row.pop("identity_user_id", None)
        if row.get("in_jurisdiction") is not True and identity_user:
            # Storage never sends identity outside the officer's area; refuse rather than show it if it ever does.
            raise AuthorityError("unavailable")
        actions = self.list_actions(CASE_HISTORY_LIMIT, None, case_id=case_id)
        try:
            identity = self._identity(identity_user) if identity_user else AnonymousReporter()
            return CaseDetail.model_validate({**row, "identity": identity, "actions": actions})
        except ValidationError:
            raise AuthorityError("unavailable") from None

    def _identity(self, user_id: str) -> SharedReporter:
        """Current account name and email, read at view time. Never cached, stored or logged."""
        try:
            user = self._db().auth.admin.get_user_by_id(str(UUID(str(user_id)))).user
            metadata = user.user_metadata if isinstance(user.user_metadata, dict) else {}
            name = metadata.get("display_name")
            return SharedReporter(email=user.email, name=name.strip() if isinstance(name, str) and name.strip() else None)
        except Exception:
            logger.warning("authority_identity_unavailable")
            raise AuthorityError("identity_unavailable") from None

    def list_actions(self, limit: int, after: tuple[datetime, UUID] | None, *,
                     case_id: UUID | None = None) -> list[ActionItem]:
        page = self._page(after)
        rows = self._rows(self._rpc("authority_list_actions", {
            "p_limit": limit, "p_after_recorded": page["p_after_time"], "p_after_id": page["p_after_id"],
            "p_case_id": str(case_id) if case_id else None,
        }))
        try:
            return [ActionItem.model_validate(_action(row)) for row in rows]
        except ValidationError:
            raise AuthorityError("unavailable") from None

    def record_action(self, case_id: UUID, decision: str, reason: str, *,
                      idempotency_key: UUID, payload_digest: str) -> ActionResult:
        data = self._rpc("authority_record_action", {
            "p_officer_email": self._officer_email, "p_case_id": str(case_id), "p_decision": decision,
            "p_reason": reason, "p_idempotency_key": str(idempotency_key), "p_payload_digest": payload_digest,
        })
        if not isinstance(data, dict):
            raise AuthorityError("unavailable")
        try:
            row = _action(data)
            for internal in ("state_after", "officer_id", "idempotency_key", "payload_digest"):
                row.pop(internal, None)
            row["case_status"] = row.pop("case_state")
            return ActionResult.model_validate(row)
        except (ValidationError, KeyError):
            raise AuthorityError("unavailable") from None

    def map_scope(self, *, everywhere: bool = False
                  ) -> tuple[set[tuple[str, str]], list[str], list[DistrictTotal]]:
        """The officer's own (country, region) pairs, their countries, and district totals of three or more."""
        data = self._rpc("authority_map_scope", {"p_everywhere": everywhere})
        try:
            own = {(str(item["country"]), str(item["region"])) for item in data["jurisdictions"]}
            countries = [str(country) for country in data["countries"]]
            totals = [DistrictTotal.model_validate({**item, "in_jurisdiction": (item["country"], item["region"]) in own})
                      for item in data["district_totals"]]
        except (ValidationError, KeyError, TypeError):
            raise AuthorityError("unavailable") from None
        if not own:
            raise AuthorityError("no_jurisdiction")
        return own, countries, totals
