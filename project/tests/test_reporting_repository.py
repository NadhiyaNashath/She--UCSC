"""Mocked persistence only; never connect to Supabase or a provider."""

from pathlib import Path
import hashlib
import hmac
import json
import re
from types import SimpleNamespace
from uuid import UUID

import pytest
from postgrest.exceptions import APIError
from pydantic import SecretStr

from app.core.auth import CurrentUser
from app.core.config import Settings
from app.modules.reports import repository as repo
from app.shared.schemas.reporting import (
    ConsentUpdateRequest, CreateReportRequest, DistrictLocation, FollowupAnswersPayload,
    FollowupSkippedPayload, PreparedText, PrepareReportRequest, ReportScope,
    TapDetailsRequest, TransientCoordinates,
)

U = UUID(int=101)
D = UUID(int=102)
O = UUID(int=103)
L = UUID(int=104)
P = UUID(int=105)
R = UUID(int=106)
K = UUID(int=107)
SCOPE = ReportScope(country="lk", region="test-region")
PEPPER = "fictional-report-owner-pepper-not-for-production"


def check(condition):
    if not condition:
        raise AssertionError("repository contract/privacy check failed")


class FakeClient:
    def __init__(self):
        self.calls = []
        self.results = []
        self.reads = []

    def rpc(self, name, args):
        self.calls.append((name, dict(args)))
        return self

    def table(self, name):
        self.reads.append((name, []))
        return self

    def __getattr__(self, name):
        if name not in {"select", "eq", "limit", "order"}:
            raise AttributeError(name)
        def record(*args, **kwargs):
            self.reads[-1][1].append((name, args, kwargs))
            return self
        return record

    def execute(self):
        if not self.results:
            raise AssertionError("unexpected database access")
        value = self.results.pop(0)
        if isinstance(value, Exception):
            raise value
        return SimpleNamespace(data=value)


@pytest.fixture
def setup(monkeypatch):
    # Accidental missing mocks cannot open a real client.
    def blocked():
        raise AssertionError("real database access forbidden")
    monkeypatch.setattr(repo, "get_admin_client", blocked)
    client = FakeClient()
    policy = repo.ReportingPolicy(
        scopes=frozenset({("lk", "test-region")}),
        notices=frozenset({("lk", "fictional-v1", "en")}),
        timezones=frozenset({("lk", "Asia/Colombo")}),
    )
    user = CurrentUser(id=U, email="fictional@example.invalid", role="traveller")
    return repo.ReportRepository(user, policy, client=client), client


def create_request(**updates):
    return CreateReportRequest.model_validate({
        "country": "lk", "region": "test-region", "preparation_id": str(P),
        "source_revision": 1, "subject": "me", "consent_notice_version": "fictional-v1",
        "notice_locale": "en", **updates,
    })


def prepared():
    return PreparedText(redacted_source_text="Fictional event near [PHONE_1].",
                        english_text="Fictional event near [PHONE_1].",
                        language="en", language_source="detected", translation_status="not_required")


def error(code, message):
    return APIError({"code": code, "message": message, "details": None, "hint": None})


def test_owner_hash_canonical_uuid_and_secret():
    expected = hmac.new(PEPPER.encode(), str(U).encode(), hashlib.sha256).hexdigest()
    check(hmac.compare_digest(repo.owner_hash(str(U).upper(), PEPPER), expected))
    check(not hmac.compare_digest(repo.owner_hash(U, PEPPER + "x"), expected))
    with pytest.raises(repo.ReportRepositoryError):
        repo.owner_hash("invalid", PEPPER)


def test_safe_digest_canonical_and_rejects_transient_inputs():
    one = TapDetailsRequest(lighting="dark", crowd="quiet")
    two = TapDetailsRequest(crowd="quiet", lighting="dark")
    check(hmac.compare_digest(repo.safe_payload_digest(one), repo.safe_payload_digest(two)))
    expected = hashlib.sha256(json.dumps(one.model_dump(exclude_none=True), sort_keys=True,
                                         separators=(",", ":")).encode()).hexdigest()
    check(hmac.compare_digest(repo.safe_payload_digest(one), expected))
    unsafe = [TransientCoordinates(kind="coordinates", latitude=6.1234, longitude=80.1234),
              PrepareReportRequest(country="lk", region="test-region", draft_id=D, operation_id=O,
                                   source_revision=1, input_method="text", confirmed_text=SecretStr("Fictional private input"))]
    for item in unsafe:
        with pytest.raises(repo.ReportRepositoryError):
            repo.safe_payload_digest(item)


def test_eight_rpc_argument_sets_match_applied_sql(setup):
    repository, client = setup
    client.results = [
        {"state": "in_progress", "generation": 1, "lease_token": str(L), "replayed": False},
        {"preparation_id": str(P), "expires_at": "2026-11-25T10:00:00Z"},
        {"report_id": str(R), "reference_code": "SS-FICTIONAL", "created": True},
        {"consent_id": str(O), "replayed": False},
        {"addition_id": str(O), "created": True},
        {"withdrawn": True, "replayed": False}, {"deleted": True, "replayed": False},
        dict.fromkeys(("preparations", "draft_state", "idempotency", "claims", "tombstones", "outbox"), 0),
    ]
    repository.accept_prepare_operation(SCOPE, draft_id=D, operation_id=O, source_revision=1)
    repository.publish_report_preparation(SCOPE, draft_id=D, operation_id=O, generation=1,
        lease_token=L, source_revision=1, input_method="text", text=prepared(),
        location=DistrictLocation(kind="district", district_id="colombo"))
    repository.create_report_from_preparation(create_request(), idempotency_key=K)
    repository.update_report_consent(SCOPE, R, ConsentUpdateRequest(choice="anonymous",
        consent_notice_version="fictional-v1", notice_locale="en"), idempotency_key=K)
    repository.add_report_addition(SCOPE, R, TapDetailsRequest(lighting="dark"), idempotency_key=K)
    repository.withdraw_report(SCOPE, R, idempotency_key=K, notice_version="fictional-v1", notice_locale="en")
    repository.delete_report(SCOPE, R, idempotency_key=K)
    repo.purge_expired_report_data(client=client)
    sql = "\n".join((Path(__file__).parents[1] / "app/db/migrations" / name).read_text()
        for name in ("005_reporting_functions.sql", "010_required_report_context.sql"))
    for name, args in client.calls:
        match = re.search(r"function public\." + name + r"\((.*?)\)\s*returns", sql, re.S)
        check(match is not None)
        declared = re.findall(r"\b(p_\w+)\s+", match.group(1))
        check(set(declared) == set(args))
        check(all(key.startswith("p_") for key in args))
        check(all(not isinstance(value, UUID) for value in args.values()))
    publish = client.calls[1][1]
    check(publish["p_ttl_seconds"] == 1800 and publish["p_centroid_latitude"] is None)
    check(client.calls[2][1]["p_user_id"] is None)


@pytest.mark.parametrize("code", sorted(repo.FIXED_DATABASE_ERRORS))
def test_fixed_database_errors(setup, code):
    repository, client = setup
    client.results = [error("P0001", code)]
    with pytest.raises(repo.ReportRepositoryError) as caught:
        repository.delete_report(SCOPE, R, idempotency_key=K)
    expected = "repository_invalid_input" if code == "follow_up_required" else code
    check(caught.value.code == expected and str(caught.value) == expected)
    if code == "report_not_found":
        check(caught.value.status_code == 404)


@pytest.mark.parametrize("failure", [0, 1, 2])
def test_unknown_failures_and_malformed_responses_do_not_leak(setup, caplog, failure):
    repository, client = setup
    sensitive = "Fictional private text 0770000000 6.1234 80.1234"
    client.results = [
        error("23514", sensitive), TimeoutError(sensitive), {"deleted": True, "replayed": False, "detail": sensitive},
    ][failure:failure + 1]
    with pytest.raises(repo.ReportRepositoryError) as caught:
        repository.delete_report(SCOPE, R, idempotency_key=K)
    check(str(caught.value) == "repository_unavailable")
    check(sensitive not in str(caught.value) + repr(caught.value) + caplog.text)
    check(caught.value.__suppress_context__)


@pytest.mark.parametrize("collisions", [1, 2])
def test_reference_collision_retries_only_once(setup, collisions):
    repository, client = setup
    collision = error("23505", 'duplicate key value violates unique constraint "reports_reference_code_key"')
    client.results = [collision] * collisions + [{"report_id": str(R), "reference_code": "SS-FICTIONAL", "created": True}]
    if collisions == 2:
        with pytest.raises(repo.ReportRepositoryError):
            repository.create_report_from_preparation(create_request(), idempotency_key=K)
    else:
        repository.create_report_from_preparation(create_request(), idempotency_key=K)
    check(len(client.calls) == 2)
    first, second = client.calls[0][1], client.calls[1][1]
    check(first["p_reference_code"] != second["p_reference_code"])
    check(hmac.compare_digest(first["p_payload_digest"], second["p_payload_digest"]))
    check(first["p_idempotency_key"] == second["p_idempotency_key"])


def test_other_unique_violation_and_network_failure_are_not_retried(setup):
    repository, client = setup
    for exc in [error("23505", 'duplicate key value violates unique constraint "other_key"'), TimeoutError()]:
        client.calls.clear()
        client.results = [exc]
        with pytest.raises(repo.ReportRepositoryError):
            repository.create_report_from_preparation(create_request(), idempotency_key=K)
        check(len(client.calls) == 1)


def test_only_authenticated_subject_used_for_consented_identity(setup):
    repository, client = setup
    client.results = [{"report_id": str(R), "reference_code": "SS-FICTIONAL", "created": False},
                      {"consent_id": str(O), "replayed": True}]
    result = repository.create_report_from_preparation(create_request(identity_sharing="share_identity"), idempotency_key=K)
    check(result["created"] is False and client.calls[-1][1]["p_user_id"] == str(U))
    repository.update_report_consent(SCOPE, R, ConsentUpdateRequest(choice="share_identity",
        consent_notice_version="fictional-v1", notice_locale="en"), idempotency_key=K)
    check(client.calls[-1][1]["p_user_id"] == str(U))


def test_invalid_policy_and_transient_location_rejected_before_rpc(setup):
    repository, client = setup
    invalid_requests = [create_request(consent_notice_version="unpublished"),
                        create_request(time={"clock_time": "10:30", "timezone": "Etc/Unknown"})]
    for request in invalid_requests:
        with pytest.raises(repo.ReportRepositoryError):
            repository.create_report_from_preparation(request, idempotency_key=K)
    for location in [TransientCoordinates(kind="coordinates", latitude=6.1234, longitude=80.1234),
                     DistrictLocation(kind="district", district_id="not-configured")]:
        with pytest.raises(repo.ReportRepositoryError):
            repository.publish_report_preparation(SCOPE, draft_id=D, operation_id=O, generation=1,
                lease_token=L, source_revision=1, input_method="text", text=prepared(), location=location)
    check(not client.calls)


@pytest.mark.parametrize("pepper", [None, "short"])
def test_owner_pepper_required_at_startup(pepper):
    settings = Settings(_env_file=None, app_env="production", nic_hash_pepper="fictional-nic-pepper-with-enough-characters",
                        report_owner_pepper=pepper)
    with pytest.raises(RuntimeError, match="REPORT_OWNER_PEPPER"):
        settings.validate_startup()


def test_owner_pepper_distinct_and_test_environment_exception():
    same = "fictional-identical-pepper-with-enough-characters"
    with pytest.raises(RuntimeError, match="distinct"):
        Settings(_env_file=None, nic_hash_pepper=same, report_owner_pepper=same).get_report_owner_pepper()
    Settings(_env_file=None, app_env="test", report_owner_pepper=None).validate_startup()


@pytest.mark.parametrize("batch", [0, -1, 1001, True])
def test_purge_bound_before_call(setup, batch):
    _, client = setup
    with pytest.raises(repo.ReportRepositoryError):
        repo.purge_expired_report_data(batch=batch, client=client)
    check(not client.calls)


def test_not_owned_receipt_is_404_and_no_report_read(setup):
    repository, client = setup
    client.results = [[]]
    with pytest.raises(repo.ReportRepositoryError) as caught:
        repository.get_report_receipt(SCOPE, R)
    check(caught.value.code == "report_not_found" and caught.value.status_code == 404)
    check(len(client.reads) == 1 and client.reads[0][0] == "report_owners")
    filters = [call[1] for call in client.reads[0][1] if call[0] == "eq"]
    check(("owner_hash", repo.owner_hash(U, PEPPER)) in filters)


def stored_row():
    return {"id": str(R), "reference_code": "SS-FICTIONAL", "country": "lk", "region": "test-region",
            "status": "received", "received_at": "2026-11-25T10:00:00Z", "source_revision": 1,
            "input_method": "text", "subject": "me", **prepared().model_dump(),
            "time_period": "morning", "incident_date": "2026-11-24", "incident_clock_time": "10:30:00",
            "incident_timezone": "Asia/Colombo", "location_kind": "district", "district_id": "colombo",
            "grid_id": None, "centroid_latitude": None, "centroid_longitude": None, "resolution_m": None}


def test_owned_receipt_reconstructs_safe_shapes(setup, caplog):
    repository, client = setup
    client.results = [[{"report_id": str(R)}], [stored_row()], [{
        "choice": "anonymous", "consent_notice_version": "fictional-v1", "notice_locale": "en",
        "decided_at": "2026-11-25T10:00:00Z",
    }]]
    receipt = repository.get_report_receipt(SCOPE, R)
    check(receipt.time.clock_time == "10:30" and receipt.location.kind == "district")
    check(receipt.location_kind == "district" and receipt.consent.choice == "anonymous")
    output = receipt.model_dump(mode="json")
    check("owner_hash" not in output and "user_id" not in output)
    check(not caplog.records)
    check(all(name != "reporter_identities" for name, _ in client.reads))


@pytest.mark.parametrize("expired", [False, True])
def test_preparation_owner_read_and_expiry(setup, expired):
    repository, client = setup
    row = {"id": str(P), "draft_id": str(D), "source_revision": 1, "country": "lk", "region": "test-region",
           "created_at": "2020-01-01T00:00:00Z", "expires_at": "2020-01-01T00:30:00Z" if expired else "2099-01-01T00:00:00Z",
           **prepared().model_dump(), "location_kind": None, "district_id": None, "grid_id": None,
           "centroid_latitude": None, "centroid_longitude": None, "resolution_m": None}
    client.results = [[row]]
    if expired:
        with pytest.raises(repo.ReportRepositoryError) as caught:
            repository.get_preparation(SCOPE, P)
        check(caught.value.code == "preparation_expired")
    else:
        result = repository.get_preparation(SCOPE, P)
        check(result.preparation_id == P and result.location is None)
    check(any(call[1] == ("owner_hash", repo.owner_hash(U, PEPPER)) for call in client.reads[0][1]))


@pytest.mark.parametrize("skipped", [False, True])
def test_followup_storage_shape_and_membership(setup, skipped):
    repository, client = setup
    qid = UUID(int=108)
    client.results = [[{"report_id": str(R)}], [{"id": str(P), "round": 1, "questions": [{
        "question_id": str(qid), "prompt": "Fictional lighting question?", "language": "en",
        "answer_type": "text", "skippable": True,
    }]}], {"addition_id": str(O), "created": True}]
    if skipped:
        payload = FollowupSkippedPayload(question_set_id=P, round=1)
    else:
        payload = FollowupAnswersPayload.model_validate({"round": 1,
            "answers": [{"question_id": str(qid), **prepared().model_dump()}]})
    repository.add_report_addition(SCOPE, R, payload, idempotency_key=K)
    args = client.calls[0][1]
    check(args["p_question_set_id"] == str(P))
    check(("question_set_id" in args["p_payload"]) == skipped)
    check("text" not in args["p_payload"])


def test_followup_unknown_question_rejected_before_write(setup):
    repository, client = setup
    client.results = [[{"report_id": str(R)}], [{"id": str(P), "round": 1, "questions": [{
        "question_id": str(UUID(int=108)), "prompt": "Fictional lighting question?", "language": "en",
        "answer_type": "text", "skippable": True,
    }]}]]
    payload = FollowupAnswersPayload.model_validate({"round": 1,
        "answers": [{"question_id": str(UUID(int=109)), **prepared().model_dump()}]})
    with pytest.raises(repo.ReportRepositoryError) as caught:
        repository.add_report_addition(SCOPE, R, payload, idempotency_key=K)
    check(caught.value.code == "question_set_mismatch" and not client.calls)


def test_factory_failure_is_fixed(setup, monkeypatch):
    repository, _ = setup
    repository._client = None
    def fail():
        raise RuntimeError("fictional private diagnostic")
    monkeypatch.setattr(repo, "get_admin_client", fail)
    with pytest.raises(repo.ReportRepositoryError) as caught:
        repository.delete_report(SCOPE, R, idempotency_key=K)
    check(str(caught.value) == "repository_unavailable")


def test_factory_is_lazy_and_role_check_is_local(monkeypatch):
    calls = []
    monkeypatch.setattr(repo, "get_admin_client", lambda: calls.append(True))
    traveller = CurrentUser(id=U, email="fictional@example.invalid", role="traveller")
    repo.ReportRepository(traveller, repo.ReportingPolicy())
    with pytest.raises(repo.ReportRepositoryError) as caught:
        repo.ReportRepository(traveller.model_copy(update={"role": "officer"}), repo.ReportingPolicy())
    check(caught.value.code == "role_not_permitted" and not calls)
