"""Owner A: persistence for live journeys, share sessions and route advice.

The API is stateless (ARCHITECTURE principle 2), so production state lives in
Supabase tables proposed in ``db/migrations/012_journeys_sharing.sql`` (owner B
to review and apply). An in-process store exists only for ``APP_ENV=dev|test``
without Supabase, so the feature can be demonstrated offline; it is lost on
restart and invisible to other workers. Production without Supabase fails
closed with StoreUnavailable (-> 503).

Privacy rules held here, not in callers:
* a share token is stored only as its SHA-256 hash; the raw token exists once,
  in the response to the traveller who created it;
* only the latest shared position is kept (one share_points row per session),
  never a track log, and it is deleted when sharing stops;
* positions are stored only while a share is active.
"""

import threading
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from typing import Literal, Protocol

from app.core.config import get_settings

JourneyStatus = Literal["active", "arrived", "stopped"]
AdviceStatus = Literal["pending", "ready", "unavailable"]


# A journey is saved a moment before its share link; do not remove it between.
UNSHARED_GRACE = timedelta(minutes=2)
PURGE_BATCH = 200


class StoreUnavailable(RuntimeError):
    """Journey storage is not configured or could not be reached."""


@dataclass(frozen=True, slots=True)
class JourneyRecord:
    id: str
    user_id: str
    country: str
    region: str
    mode: str
    status: JourneyStatus
    destination: tuple[float, float]
    destination_label: str
    geometry: list[tuple[float, float]]
    eta_minutes: float
    started_at: datetime
    expires_at: datetime
    ended_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class ShareRecord:
    id: str
    journey_id: str
    token_hash: str
    country: str
    region: str
    created_at: datetime
    expires_at: datetime
    revoked_at: datetime | None = None
    position: tuple[float, float] | None = None
    accuracy_m: float | None = None
    position_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class AdviceRecord:
    case_id: str
    country: str
    region: str
    status: AdviceStatus
    created_at: datetime
    expires_at: datetime
    route_tools: list[dict] = field(default_factory=list)
    summary: str = ""
    advice: str | None = None
    source: Literal["route_risk_agent", "template"] | None = None
    # Graph input the job needs beyond the tool output: the traveller's
    # situation and the area report-count lookup (aggregates, no coordinates).
    context: dict = field(default_factory=dict)
    corridor: list[dict] = field(default_factory=list)
    evidence_quality: str | None = None
    # Every agent message of the route graph (sender, receiver, content, time,
    # latency), kept with the advice for the trace viewer and evaluation.
    trace: list[dict] = field(default_factory=list)
    # The whole case record after the route graph, so a recorded journey can be
    # replayed through any single agent for testing (proposal 5.2). Aggregate
    # tool output and agent sections only: no coordinates, no account id.
    case_record: dict = field(default_factory=dict)


class JourneyStore(Protocol):
    def create_journey(self, record: JourneyRecord) -> None: ...
    def get_journey(self, journey_id: str) -> JourneyRecord | None: ...
    def set_journey_status(self, journey_id: str, status: JourneyStatus, ended_at: datetime | None) -> None: ...
    def create_share(self, record: ShareRecord) -> None: ...
    def get_share(self, share_id: str) -> ShareRecord | None: ...
    def get_share_by_hash(self, token_hash: str) -> ShareRecord | None: ...
    def active_share(self, journey_id: str, now: datetime) -> ShareRecord | None: ...
    def set_share_position(self, share_id: str, position: tuple[float, float], accuracy_m: float | None,
                           at: datetime) -> None: ...
    def revoke_shares(self, journey_id: str, at: datetime, share_id: str | None = None) -> None: ...
    def end_share_on_arrival(self, share_id: str, until: datetime) -> None: ...
    def set_share_expiry(self, share_id: str, expires_at: datetime) -> None: ...
    def delete_journey(self, journey_id: str) -> None: ...
    def put_advice(self, record: AdviceRecord) -> None: ...
    def get_advice(self, case_id: str) -> AdviceRecord | None: ...
    def purge_expired(self, now: datetime) -> None: ...


class MemoryJourneyStore:
    """Dev/test only. One process, lost on restart."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.journeys: dict[str, JourneyRecord] = {}
        self.shares: dict[str, ShareRecord] = {}
        self.advice: dict[str, AdviceRecord] = {}

    def clear(self) -> None:
        with self._lock:
            self.journeys.clear()
            self.shares.clear()
            self.advice.clear()

    def create_journey(self, record: JourneyRecord) -> None:
        with self._lock:
            self.journeys[record.id] = record

    def get_journey(self, journey_id: str) -> JourneyRecord | None:
        return self.journeys.get(journey_id)

    def set_journey_status(self, journey_id: str, status: JourneyStatus, ended_at: datetime | None) -> None:
        with self._lock:
            if journey_id in self.journeys:
                self.journeys[journey_id] = replace(self.journeys[journey_id], status=status, ended_at=ended_at)

    def create_share(self, record: ShareRecord) -> None:
        with self._lock:
            self.shares[record.id] = record

    def get_share(self, share_id: str) -> ShareRecord | None:
        return self.shares.get(share_id)

    def get_share_by_hash(self, token_hash: str) -> ShareRecord | None:
        return next((s for s in self.shares.values() if s.token_hash == token_hash), None)

    def active_share(self, journey_id: str, now: datetime) -> ShareRecord | None:
        return next((s for s in self.shares.values() if s.journey_id == journey_id
                     and s.revoked_at is None and s.expires_at > now), None)

    def set_share_position(self, share_id: str, position: tuple[float, float], accuracy_m: float | None,
                           at: datetime) -> None:
        with self._lock:
            if share_id in self.shares:
                self.shares[share_id] = replace(self.shares[share_id], position=position,
                                                accuracy_m=accuracy_m, position_at=at)

    def revoke_shares(self, journey_id: str, at: datetime, share_id: str | None = None) -> None:
        with self._lock:
            for key, share in list(self.shares.items()):
                if share.journey_id == journey_id and (share_id is None or key == share_id):
                    # Stopped means the position is gone, not merely hidden.
                    self.shares[key] = replace(share, revoked_at=share.revoked_at or at,
                                               position=None, accuracy_m=None, position_at=None)

    def end_share_on_arrival(self, share_id: str, until: datetime) -> None:
        with self._lock:
            if share_id in self.shares:
                share = self.shares[share_id]
                self.shares[share_id] = replace(share, position=None, accuracy_m=None, position_at=None,
                                                expires_at=min(share.expires_at, until))

    def set_share_expiry(self, share_id: str, expires_at: datetime) -> None:
        with self._lock:
            if share_id in self.shares:
                self.shares[share_id] = replace(self.shares[share_id], expires_at=expires_at)

    def delete_journey(self, journey_id: str) -> None:
        with self._lock:
            self.journeys.pop(journey_id, None)
            for key, share in list(self.shares.items()):
                if share.journey_id == journey_id:
                    del self.shares[key]

    def put_advice(self, record: AdviceRecord) -> None:
        with self._lock:
            self.advice[record.case_id] = record

    def get_advice(self, case_id: str) -> AdviceRecord | None:
        return self.advice.get(case_id)

    def purge_expired(self, now: datetime) -> None:
        with self._lock:
            for key, share in list(self.shares.items()):
                if share.expires_at <= now or share.revoked_at is not None:
                    del self.shares[key]
            shared = {share.journey_id for share in self.shares.values()}
            for key, journey in list(self.journeys.items()):
                # A journey is only kept while a live link points at it.
                if journey.expires_at <= now or (key not in shared and journey.started_at <= now - UNSHARED_GRACE):
                    del self.journeys[key]
            for key, advice in list(self.advice.items()):
                if advice.expires_at <= now:
                    del self.advice[key]


def _ts(value: object) -> datetime | None:
    if value is None:
        return None
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


class SupabaseJourneyStore:
    """Service-role access to the tables in migration 012. Errors never carry row data."""

    def __init__(self) -> None:
        from app.core.db import get_admin_client

        self._db = get_admin_client()

    def _run(self, request):
        try:
            return request.execute().data
        except Exception:
            raise StoreUnavailable("journey_store_unavailable") from None

    def create_journey(self, r: JourneyRecord) -> None:
        self._run(self._db.table("journeys").insert({
            "id": r.id, "user_id": r.user_id, "country": r.country, "region": r.region, "mode": r.mode,
            "status": r.status, "destination_latitude": r.destination[0], "destination_longitude": r.destination[1],
            "destination_label": r.destination_label, "geometry": [[lat, lng] for lat, lng in r.geometry],
            "eta_minutes": r.eta_minutes, "started_at": r.started_at.isoformat(),
            "expires_at": r.expires_at.isoformat(),
        }))

    def get_journey(self, journey_id: str) -> JourneyRecord | None:
        rows = self._run(self._db.table("journeys").select("*").eq("id", journey_id).limit(1))
        if not rows:
            return None
        row = rows[0]
        return JourneyRecord(
            id=str(row["id"]), user_id=str(row["user_id"]), country=row["country"], region=row["region"],
            mode=row["mode"], status=row["status"],
            destination=(row["destination_latitude"], row["destination_longitude"]),
            destination_label=row["destination_label"], geometry=[tuple(p) for p in row["geometry"]],
            eta_minutes=row["eta_minutes"], started_at=_ts(row["started_at"]), expires_at=_ts(row["expires_at"]),
            ended_at=_ts(row.get("ended_at")),
        )

    def set_journey_status(self, journey_id: str, status: JourneyStatus, ended_at: datetime | None) -> None:
        self._run(self._db.table("journeys").update({
            "status": status, "ended_at": ended_at.isoformat() if ended_at else None,
        }).eq("id", journey_id))

    def create_share(self, r: ShareRecord) -> None:
        self._run(self._db.table("share_sessions").insert({
            "id": r.id, "journey_id": r.journey_id, "token_hash": r.token_hash, "country": r.country,
            "region": r.region, "created_at": r.created_at.isoformat(), "expires_at": r.expires_at.isoformat(),
        }))

    def _share(self, rows: list[dict]) -> ShareRecord | None:
        if not rows:
            return None
        row = rows[0]
        point = self._run(self._db.table("share_points").select("*").eq("session_id", row["id"]).limit(1))
        p = point[0] if point else None
        return ShareRecord(
            id=str(row["id"]), journey_id=str(row["journey_id"]), token_hash=row["token_hash"],
            country=row["country"], region=row["region"], created_at=_ts(row["created_at"]),
            expires_at=_ts(row["expires_at"]), revoked_at=_ts(row.get("revoked_at")),
            position=(p["latitude"], p["longitude"]) if p else None,
            accuracy_m=p.get("accuracy_m") if p else None, position_at=_ts(p["recorded_at"]) if p else None,
        )

    def get_share(self, share_id: str) -> ShareRecord | None:
        return self._share(self._run(self._db.table("share_sessions").select("*").eq("id", share_id).limit(1)))

    def get_share_by_hash(self, token_hash: str) -> ShareRecord | None:
        return self._share(self._run(
            self._db.table("share_sessions").select("*").eq("token_hash", token_hash).limit(1)))

    def active_share(self, journey_id: str, now: datetime) -> ShareRecord | None:
        return self._share(self._run(
            self._db.table("share_sessions").select("*").eq("journey_id", journey_id)
            .is_("revoked_at", "null").gt("expires_at", now.isoformat()).limit(1)))

    def set_share_position(self, share_id: str, position: tuple[float, float], accuracy_m: float | None,
                           at: datetime) -> None:
        self._run(self._db.table("share_points").upsert({
            "session_id": share_id, "latitude": position[0], "longitude": position[1],
            "accuracy_m": accuracy_m, "recorded_at": at.isoformat(),
        }, on_conflict="session_id"))

    def revoke_shares(self, journey_id: str, at: datetime, share_id: str | None = None) -> None:
        request = self._db.table("share_sessions").select("id").eq("journey_id", journey_id)
        ids = [row["id"] for row in self._run(request if share_id is None else request.eq("id", share_id))]
        if not ids:
            return
        self._run(self._db.table("share_points").delete().in_("session_id", ids))
        self._run(self._db.table("share_sessions").update({"revoked_at": at.isoformat()})
                  .in_("id", ids).is_("revoked_at", "null"))

    def put_advice(self, r: AdviceRecord) -> None:
        self._run(self._db.table("route_advice").upsert({
            "case_id": r.case_id, "country": r.country, "region": r.region, "status": r.status,
            "route_tools": r.route_tools, "summary": r.summary, "advice": r.advice, "source": r.source,
            "context": r.context, "corridor": r.corridor, "evidence_quality": r.evidence_quality,
            "trace": r.trace, "case_record": r.case_record,
            "created_at": r.created_at.isoformat(), "expires_at": r.expires_at.isoformat(),
        }, on_conflict="case_id"))

    def get_advice(self, case_id: str) -> AdviceRecord | None:
        rows = self._run(self._db.table("route_advice").select("*").eq("case_id", case_id).limit(1))
        if not rows:
            return None
        row = rows[0]
        return AdviceRecord(
            case_id=str(row["case_id"]), country=row["country"], region=row["region"], status=row["status"],
            created_at=_ts(row["created_at"]), expires_at=_ts(row["expires_at"]),
            route_tools=row.get("route_tools") or [], summary=row.get("summary") or "",
            advice=row.get("advice"), source=row.get("source"), context=row.get("context") or {},
            corridor=row.get("corridor") or [], evidence_quality=row.get("evidence_quality"),
            trace=row.get("trace") or [], case_record=row.get("case_record") or {},
        )

    def end_share_on_arrival(self, share_id: str, until: datetime) -> None:
        self._run(self._db.table("share_points").delete().eq("session_id", share_id))
        self._run(self._db.table("share_sessions").update({"expires_at": until.isoformat()})
                  .eq("id", share_id).gt("expires_at", until.isoformat()))

    def set_share_expiry(self, share_id: str, expires_at: datetime) -> None:
        self._run(self._db.table("share_sessions").update({"expires_at": expires_at.isoformat()}).eq("id", share_id))

    def delete_journey(self, journey_id: str) -> None:
        # Its share links and positions go with it (on delete cascade).
        self._run(self._db.table("journeys").delete().eq("id", journey_id))

    def purge_expired(self, now: datetime) -> None:
        # The function (migration 012) clears expired positions and advice by the
        # database clock; dead links and the journeys they pointed at go here.
        self._run(self._db.rpc("purge_expired_journey_data", {}))
        self._run(self._db.table("share_sessions").delete().lte("expires_at", now.isoformat()))
        self._run(self._db.table("share_sessions").delete().not_.is_("revoked_at", "null"))
        shared = {row["journey_id"] for row in self._run(self._db.table("share_sessions").select("journey_id"))}
        old = self._run(self._db.table("journeys").select("id")
                        .lte("started_at", (now - UNSHARED_GRACE).isoformat()).limit(PURGE_BATCH))
        unshared = [row["id"] for row in old if row["id"] not in shared]
        if unshared:
            self._run(self._db.table("journeys").delete().in_("id", unshared))


memory_store = MemoryJourneyStore()


def get_store() -> JourneyStore:
    from app.modules.journeys.config import get_journey_settings

    settings = get_settings()
    if get_journey_settings().journey_store == "memory" and settings.app_env in ("dev", "test"):
        return memory_store
    if settings.supabase_url and settings.supabase_secret_key:
        try:
            return SupabaseJourneyStore()
        except Exception:
            raise StoreUnavailable("journey_store_unavailable") from None
    if settings.app_env in ("dev", "test"):
        return memory_store
    raise StoreUnavailable("journey_store_not_configured")
