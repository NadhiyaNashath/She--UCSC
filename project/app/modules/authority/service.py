"""Owner C: authority console behaviour between the routes and storage."""

import asyncio
import base64
import binascii
from datetime import datetime
import hashlib
import json
import logging
from uuid import UUID

from starlette.concurrency import run_in_threadpool

# Modules never import each other directly; the tool registry is the shared seam for the reports
# module's redaction tool, the same one applied to report text. It is a pure function: no agent runs.
from app.agents.base import create_tool_registry
from app.core.countries import get_country
from app.modules.authority.repository import AuthorityError, AuthorityRepository
from app.modules.authority.schemas import (
    MAX_REASON_LENGTH, ActionRequest, ActionResult, ActionsResponse, AuthorityArea, AuthorityHotspotsResponse,
    CaseDetail, CasesResponse,
)
# Shared contract: the hotspots module's published areas arrive as a HotspotSource injected by main.py.
from app.shared.schemas.hotspots import HotspotQuery, HotspotSource

DEFAULT_PAGE = 50
MAX_PAGE = 100
MAX_CURSOR_LENGTH = 200


def encode_cursor(moment: datetime, record_id: UUID) -> str:
    """Opaque keyset position: a timestamp and a record ID, nothing about the content."""
    raw = f"{moment.isoformat()}|{record_id}".encode("ascii")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def decode_cursor(cursor: str | None) -> tuple[datetime, UUID] | None:
    if cursor is None:
        return None
    try:
        if not 1 <= len(cursor) <= MAX_CURSOR_LENGTH:
            raise ValueError
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)).decode("ascii")
        moment_text, id_text = raw.split("|")
        moment, record_id = datetime.fromisoformat(moment_text), UUID(id_text)
        if moment.tzinfo is None or str(record_id) != id_text or encode_cursor(moment, record_id) != cursor:
            raise ValueError
        return moment, record_id
    except (ValueError, UnicodeDecodeError, binascii.Error):
        raise AuthorityError("invalid_input") from None


def _page(items: list, limit: int, position) -> tuple[list, str | None]:
    """Storage returns one extra row when another page exists."""
    if len(items) <= limit:
        return items, None
    items = items[:limit]
    return items, encode_cursor(*position(items[-1]))


def list_cases(repository: AuthorityRepository, limit: int, cursor: str | None, *,
               everywhere: bool = False) -> CasesResponse:
    cases = repository.list_cases(limit + 1, decode_cursor(cursor), everywhere=everywhere)
    cases, next_cursor = _page(cases, limit, lambda item: (item.escalated_at, item.id))
    return CasesResponse(cases=cases, next_cursor=next_cursor)


def get_case(repository: AuthorityRepository, case_id: UUID) -> CaseDetail:
    return repository.get_case(case_id)


def list_actions(repository: AuthorityRepository, limit: int, cursor: str | None) -> ActionsResponse:
    actions = repository.list_actions(limit + 1, decode_cursor(cursor))
    actions, next_cursor = _page(actions, limit, lambda item: (item.recorded_at, item.id))
    return ActionsResponse(actions=actions, next_cursor=next_cursor)


def safe_reason(reason: str) -> str:
    """Mask phone numbers, emails and ID numbers before a reason is stored or shown again.

    Names and addresses are not detected (reporting-contract section 17), so the console still asks
    officers not to write them.
    """
    text = create_tool_registry().get("redact")(reason).text.strip()
    if not 1 <= len(text) <= MAX_REASON_LENGTH:
        raise AuthorityError("invalid_input")
    return text


def record_action(repository: AuthorityRepository, case_id: UUID, request: ActionRequest,
                  idempotency_key: UUID) -> ActionResult:
    reason = safe_reason(request.reason)
    # Digest of the stored (masked) values only, used to tell a true repeat from a reused key.
    digest = hashlib.sha256(json.dumps({"case_id": str(case_id), "decision": request.decision, "reason": reason},
                                       sort_keys=True, separators=(",", ":"), ensure_ascii=False)
                            .encode("utf-8")).hexdigest()
    return repository.record_action(case_id, request.decision, reason,
                                    idempotency_key=idempotency_key, payload_digest=digest)


# The window the hotspot job precomputes; the traveller map defaults to it too.
HOTSPOT_WINDOW_DAYS = 30
MAX_AREAS = 500
logger = logging.getLogger("safestep.authority")


async def hotspots(repository: AuthorityRepository, source: HotspotSource | None, *,
                   everywhere: bool = False) -> AuthorityHotspotsResponse:
    """The hotspots module's published areas for the officer's regions (or, read-only, every region of their
    countries), plus district totals.

    The areas come through the shared HotspotSource contract (the same one journeys uses), so officers and
    travellers see the same areas, with the same three-report floor, freshness and withdrawal handling. Regions
    for the whole-country view come from the country configuration (reporting.regions).
    """
    own, countries, district_totals = await run_in_threadpool(lambda: repository.map_scope(everywhere=everywhere))
    if source is None:
        raise AuthorityError("unavailable")
    try:
        scope = sorted({(country, region) for country in countries for region in get_country(country).reporting.regions}
                       if everywhere else own)

        async def read(country: str, region: str) -> list[AuthorityArea]:
            box = get_country(country).map_region.bounding_box
            query = HotspotQuery(country=country, region=region, south=box.south, west=box.west,
                                 north=box.north, east=box.east, time_period="all",
                                 window_days=HOTSPOT_WINDOW_DAYS)
            return [AuthorityArea(
                id=f"{region}/{area.id}", country=country, region=region, in_jurisdiction=(country, region) in own,
                centre=area.center, radius_m=area.radius_m, report_count=area.report_count, intensity=area.intensity,
                incident_categories=area.incident_categories, safety_concerns=area.safety_concerns,
            ) for area in await source(query)]

        # One request per region, at the same time: a region filter makes the hotspots module cluster that region.
        areas = [area for found in await asyncio.gather(*(read(*key) for key in scope)) for area in found]
    except AuthorityError:
        raise
    except Exception:
        # Fixed event only: the hotspots module's errors never carry content, but are not forwarded either.
        logger.warning("authority_hotspots_unavailable")
        raise AuthorityError("unavailable") from None
    areas.sort(key=lambda area: (-area.report_count, area.id))
    return AuthorityHotspotsResponse(scope="all" if everywhere else "mine", window_days=HOTSPOT_WINDOW_DAYS,
                                     areas=areas[:MAX_AREAS], district_totals=district_totals)
