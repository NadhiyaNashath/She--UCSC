"""Create-route tests use only a fake owner-bound repository."""

from datetime import datetime, timezone
from uuid import UUID

from fastapi.testclient import TestClient

from app.modules.reports import router as router_module
from app.modules.reports.repository import ReportRepositoryError
from app.shared.schemas.reporting import ReportReceipt
from main import create_app

PREP = "00000000-0000-4000-8000-000000000031"
REPORT = "00000000-0000-4000-8000-000000000032"
KEY = "00000000-0000-4000-8000-000000000033"


def body(**changes):
    return {"country": "lk", "region": "western", "preparation_id": PREP, "source_revision": 1,
            "subject": "me", "consent_notice_version": "v1", "notice_locale": "en", **changes}


def receipt():
    return ReportReceipt.model_validate({
        "report_id": REPORT, "reference_code": "SS-FICTIONAL", "status": "received",
        "received_at": "2026-11-26T10:00:00Z", "country": "lk", "region": "western",
        "source_revision": 1, "input_method": "text", "subject": "me",
        "redacted_source_text": "Fictional [PERSON_1].", "english_text": "Fictional [PERSON_1].",
        "language": "en", "language_source": "detected", "translation_status": "not_required",
        "location_kind": None, "location": None,
        "consent": {"choice": "anonymous", "consent_notice_version": "v1", "notice_locale": "en",
                    "decided_at": "2026-11-26T10:00:00Z"},
    })


class FakeRepository:
    def __init__(self, created=True, error=None, receipt_error=None):
        self.created, self.error, self.receipt_error, self.calls = created, error, receipt_error, []
    def create_report_from_preparation(self, request, *, idempotency_key):
        self.calls.append((request, idempotency_key))
        if self.error: raise self.error
        return {"report_id": REPORT, "reference_code": "SS-FICTIONAL", "created": self.created}
    def get_report_receipt(self, scope, report_id):
        if self.receipt_error:
            error, self.receipt_error = self.receipt_error, None
            raise error
        return receipt()


def test_create_and_replay_are_owner_authenticated(monkeypatch):
    repository = FakeRepository()
    enqueued = []
    monkeypatch.setattr(router_module, "build_report_repository", lambda user: repository)
    monkeypatch.setattr(router_module, "enqueue_job", lambda *args: enqueued.append(args))
    with TestClient(create_app()) as client:
        response = client.post("/reports", json=body(), headers={"X-Dev-Role": "traveller", "Idempotency-Key": KEY})
        assert response.status_code == 201 and response.headers["location"] == f"/reports/{REPORT}"
        assert repository.calls[0][1] == UUID(KEY)
        assert len(enqueued) == 1
        assert enqueued[0][0] == "report_analysis"
        assert str(enqueued[0][1].report_id) == REPORT
        assert enqueued[0][1].country == "lk" and enqueued[0][1].region == "western"
        repository.created = False
        replay = client.post("/reports", json=body(), headers={"X-Dev-Role": "traveller", "Idempotency-Key": KEY})
        assert replay.status_code == 200
        # A replay enqueues again, so a job lost after the first attempt still runs;
        # the job itself skips an analysis that is no longer pending.
        assert len(enqueued) == 2
        assert str(enqueued[1][1].report_id) == REPORT
        assert client.post("/reports", json=body(), headers={"Idempotency-Key": KEY}).status_code == 401


def test_a_retry_after_a_failed_receipt_read_still_starts_the_analysis(monkeypatch):
    # The report is created, but reading the receipt fails, so the client sees 503
    # and retries with the same key. The retry is a replay and must enqueue the job.
    repository = FakeRepository(receipt_error=ReportRepositoryError("repository_unavailable"))
    enqueued = []
    monkeypatch.setattr(router_module, "build_report_repository", lambda user: repository)
    monkeypatch.setattr(router_module, "enqueue_job", lambda *args: enqueued.append(args))
    headers = {"X-Dev-Role": "traveller", "Idempotency-Key": KEY}
    with TestClient(create_app()) as client:
        assert client.post("/reports", json=body(), headers=headers).status_code == 503
        assert enqueued == []
        repository.created = False
        assert client.post("/reports", json=body(), headers=headers).status_code == 200
    assert len(enqueued) == 1 and str(enqueued[0][1].report_id) == REPORT


def test_enqueue_failure_does_not_change_success_or_log_diagnostics(monkeypatch):
    repository = FakeRepository()
    messages = []

    class Logger:
        def warning(self, message, *args):
            messages.append(message % args)

    monkeypatch.setattr(router_module, "build_report_repository", lambda user: repository)
    monkeypatch.setattr(router_module, "_ANALYSIS_LOG", Logger())
    monkeypatch.setattr(router_module, "enqueue_job", lambda *args: (_ for _ in ()).throw(RuntimeError("fictional private diagnostic")))
    with TestClient(create_app()) as client:
        response = client.post("/reports", json=body(), headers={"X-Dev-Role": "traveller", "Idempotency-Key": KEY})
    assert response.status_code == 201
    assert "report_analysis_enqueue_failed" in " ".join(messages)
    assert "fictional private diagnostic" not in " ".join(messages)


def test_create_failures_never_echo_body_values_or_logs(monkeypatch, caplog):
    sensitive = "Fictional private narrative 0770000000 6.125 80.250"
    repository = FakeRepository(error=ReportRepositoryError("repository_unavailable"))
    monkeypatch.setattr(router_module, "build_report_repository", lambda user: repository)
    with TestClient(create_app()) as client:
        response = client.post("/reports", json=body(extra=sensitive), headers={"X-Dev-Role": "traveller", "Idempotency-Key": KEY})
        assert response.status_code == 422
        assert sensitive not in response.text + caplog.text
        response = client.post("/reports", json=body(), headers={"X-Dev-Role": "traveller", "Idempotency-Key": KEY})
        assert response.status_code == 503
        assert sensitive not in response.text + caplog.text
