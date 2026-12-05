"""S1: per-user limits on report preparation and creation (migration 021)."""

import re
from pathlib import Path
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from app.core.auth import CurrentUser
from app.modules.reports import router as router_module
from app.modules.reports.repository import ReportRepository, ReportRepositoryError
from main import create_app
from test_reporting_create import KEY, FakeRepository as CreateRepository, body as create_body
from test_reporting_integrity_prepare import payload
from app.modules.reports.prepare import get_country, reporting_policy

MIGRATION = Path(__file__).parents[1] / "app/db/migrations/021_report_rate_limits.sql"
TRAVELLER = {"X-Dev-Role": "traveller"}


class RecordingRpc:
    """A Supabase client double that records rpc calls and returns fixed data."""

    def __init__(self, data):
        self.data, self.calls = data, []

    def rpc(self, name, args):
        self.calls.append((name, dict(args)))
        return self

    def execute(self):
        return type("Result", (), {"data": self.data})()


class QuotaRepository(CreateRepository):
    def __init__(self, *, allowed=True, error=None):
        super().__init__()
        self.allowed, self.quota_error, self.quota_calls = allowed, error, []

    def consume_report_quota(self, action, *, per_hour, per_day, idempotency_key=None):
        self.quota_calls.append((action, per_hour, per_day, idempotency_key))
        if self.quota_error:
            raise self.quota_error
        return self.allowed


class Coordinator:
    def __init__(self):
        self.calls = 0

    async def prepare(self, request):
        self.calls += 1
        raise router_module.PrepareError("PROCESSING_UNAVAILABLE")


def prepare_body():
    request = payload(confirmed_text="A fictional incident at the bus stop.")
    return {**request.model_dump(mode="json", exclude_none=True),
            "confirmed_text": request.confirmed_text.get_secret_value()}


def post_prepare(monkeypatch, repository):
    coordinator = Coordinator()
    monkeypatch.setattr(router_module, "build_report_repository", lambda user: repository)
    monkeypatch.setattr(router_module, "build_prepare_coordinator", lambda user: coordinator)
    with TestClient(create_app()) as client:
        response = client.post("/reports/prepare", json=prepare_body(), headers=TRAVELLER)
    return response, coordinator


def test_prepare_over_the_limit_is_refused_before_any_model_call(monkeypatch):
    repository = QuotaRepository(allowed=False)
    response, coordinator = post_prepare(monkeypatch, repository)
    assert response.status_code == 429 and response.headers["retry-after"] == "3600"
    assert response.json()["error"]["code"] == "RATE_LIMITED"
    assert response.json()["error"]["message_key"] == "reporting.errors.rateLimit"
    assert coordinator.calls == 0
    assert repository.quota_calls == [("prepare", 20, 60, None)]


def test_prepare_within_the_limit_goes_ahead(monkeypatch):
    response, coordinator = post_prepare(monkeypatch, QuotaRepository(allowed=True))
    assert coordinator.calls == 1 and response.status_code == 503


def test_a_limiter_fault_never_blocks_a_report(monkeypatch):
    messages = []
    monkeypatch.setattr(router_module, "_QUOTA_LOG",
                        type("Log", (), {"warning": lambda self, message, *args: messages.append(message % args)})())
    response, coordinator = post_prepare(
        monkeypatch, QuotaRepository(error=ReportRepositoryError("repository_unavailable")))
    assert coordinator.calls == 1 and response.status_code != 429
    assert messages == ["report_quota_unavailable action=prepare"]


def post_create(monkeypatch, repository, enqueued):
    monkeypatch.setattr(router_module, "build_report_repository", lambda user: repository)
    monkeypatch.setattr(router_module, "enqueue_job", lambda *args: enqueued.append(args))
    with TestClient(create_app()) as client:
        return client.post("/reports", json=create_body(), headers={**TRAVELLER, "Idempotency-Key": KEY})


def test_create_over_the_limit_creates_nothing(monkeypatch):
    repository, enqueued = QuotaRepository(allowed=False), []
    response = post_create(monkeypatch, repository, enqueued)
    assert response.status_code == 429 and response.json()["error"]["code"] == "RATE_LIMITED"
    assert repository.calls == [] and enqueued == []


def test_create_passes_its_idempotency_key_so_a_retry_is_not_counted(monkeypatch):
    repository, enqueued = QuotaRepository(allowed=True), []
    response = post_create(monkeypatch, repository, enqueued)
    assert response.status_code == 201 and len(repository.calls) == 1
    assert repository.quota_calls == [("create", 10, 30, UUID(KEY))]


def test_repository_sends_the_owner_hash_and_limits_never_the_user_id():
    database = RecordingRpc(True)
    user = CurrentUser(id="00000000-0000-4000-8000-0000000000c1", role="traveller",
                       email="fictional@example.invalid")
    policy = reporting_policy(get_country("lk"))
    repository = ReportRepository(user, policy, client=database)
    assert repository.consume_report_quota("create", per_hour=10, per_day=30, idempotency_key=UUID(KEY)) is True
    name, args = database.calls[0]
    assert name == "consume_report_attempt"
    assert re.fullmatch(r"[0-9a-f]{64}", args["p_owner_hash"])
    assert str(user.id) not in str(args)
    assert args | {"p_owner_hash": "x"} == {"p_owner_hash": "x", "p_action": "create", "p_max_per_hour": 10,
                                           "p_max_per_day": 30, "p_idempotency_key": KEY}
    with pytest.raises(ReportRepositoryError):
        repository.consume_report_quota("delete", per_hour=1, per_day=1)
    with pytest.raises(ReportRepositoryError):
        ReportRepository(user, policy, client=RecordingRpc({"unexpected": 1})).consume_report_quota(
            "prepare", per_hour=1, per_day=1)


def compact(text: str) -> str:
    return re.sub(r"\s+", " ", text)


def test_migration_follows_the_signup_limiter_pattern():
    sql = compact(MIGRATION.read_text(encoding="utf-8"))
    assert "constraint report_rate_limits_pkey primary key (owner_hash, action)" in sql
    assert "alter table public.report_rate_limits enable row level security" in sql
    assert "revoke all on public.report_rate_limits from public, anon, authenticated" in sql
    assert "for update" in sql and "clock_timestamp()" in sql
    assert "where t > instant - interval '1 day'" in sql and "t > instant - interval '1 hour'" in sql
    assert ("k.owner_hash = p_owner_hash and k.operation_kind = p_action "
            "and k.idempotency_key = p_idempotency_key") in sql
    assert ("revoke all on function public.consume_report_attempt(text, text, integer, integer, uuid) "
            "from public, anon, authenticated") in sql
    assert "security invoker set search_path = ''" in sql
