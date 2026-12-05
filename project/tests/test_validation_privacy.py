"""Real app 422 tests, fictional sentinels, no input/output in failure messages."""

from io import StringIO
import json
import logging

from fastapi.exceptions import RequestValidationError
from fastapi.testclient import TestClient
import pytest
from starlette.requests import Request

from app.core.logging import JsonFormatter, RequestIdMiddleware
from app.core.validation import request_validation_error_handler
from app.modules.auth.router import signup_client
from app.modules.auth.schemas import ELIGIBILITY_ERROR
from app.shared.schemas.validation import ValidationErrorResponse
from main import create_app

# POST /reports is now the authenticated create route and has dedicated create
# privacy tests. These two legacy stub routes remain useful validation probes.
PATHS = ("/reports/fixture/followup", "/reports/fixture/consent")


def _check(condition):
    if not condition:
        raise AssertionError("validation_privacy_expectation_failed")


def _sentinels():
    phone = "077" + "0" * 7
    text = "Fictional private validation sentinel " + phone
    latitude, longitude = 1 + 1 / 8192, 2 + 1 / 16384
    return text, phone, latitude, longitude


def _payload():
    text, phone, latitude, longitude = _sentinels()
    return {"country": "lk", "region": "fixture-region", "text": text,
            "phone": phone, "latitude": latitude, "longitude": longitude,
            "location": {"latitude": latitude, "longitude": longitude}, "consent": False}


@pytest.fixture
def private_client(monkeypatch, caplog):
    # safestep does not propagate to root; explicitly capture both LogRecords
    # and its actual JSON stream rather than relying on caplog alone.
    output = StringIO()
    handler = logging.StreamHandler(output)
    handler.setFormatter(JsonFormatter())
    monkeypatch.setattr(logging.getLogger("safestep"), "handlers", [handler, caplog.handler])
    app = create_app()
    with TestClient(app) as client:
        client.headers.update({"X-Dev-Role": "traveller"})
        yield client, output, app


def _no_leaks(response, output, caplog):
    _check(response.status_code == 422)
    _check(response.headers.get("cache-control") == "no-store")
    wire = response.text
    logs = output.getvalue() + caplog.text
    # Check unformatted LogRecord arguments/extras too, not just the formatter.
    for record in caplog.records:
        _check(record.exc_info is None and record.stack_info is None)
        logs += str(record.__dict__)
    for value in _sentinels():
        _check(str(value) not in wire and str(value) not in logs)
    parsed = ValidationErrorResponse.model_validate(response.json())
    _check(1 <= len(parsed.detail) <= 32)
    _check(set(response.json()) == {"detail"})
    _check(all(set(issue) == {"field", "type"} for issue in response.json()["detail"]))
    forbidden = {"input", "ctx", "msg", "body", "url", "loc"}
    _check(all(not forbidden.intersection(issue) for issue in response.json()["detail"]))


@pytest.mark.parametrize("route_index", range(len(PATHS)))
@pytest.mark.parametrize("case_index", range(7))
def test_existing_report_route_422_and_all_captured_logs_are_private(private_client, caplog, route_index, case_index):
    client, output, _ = private_client
    body = _payload()
    text, phone, latitude, longitude = _sentinels()
    if case_index == 1:
        body["text"] = {"nested": [text, phone, latitude, longitude]}
    elif case_index == 2:
        body["channel"] = text
        body["consent"] = text
    elif case_index == 3:
        body["country"] = text
        body["region"] = [phone, latitude, longitude]
    elif case_index == 4:
        body[text + str(latitude)] = {"nested": [phone, longitude]}
    elif case_index == 5:
        body["text"] = text + "x" * 10001
    with caplog.at_level(logging.DEBUG):
        if case_index == 6:
            response = client.post(PATHS[route_index], json=[body])
        else:
            response = client.post(PATHS[route_index], json=body)
    _no_leaks(response, output, caplog)


@pytest.mark.parametrize("route_index", range(len(PATHS)))
def test_malformed_json_never_echoes_decoder_input_or_context(private_client, caplog, route_index):
    client, output, _ = private_client
    broken = json.dumps(_payload())[:-1] + ",}"
    with caplog.at_level(logging.DEBUG):
        response = client.post(PATHS[route_index], content=broken, headers={"Content-Type": "application/json"})
    _no_leaks(response, output, caplog)
    _check(response.json() == {"detail": [{"field": "request", "type": "json_invalid"}]})


def test_handler_registered_app_wide_and_nested_route_errors_are_safe(private_client, caplog):
    client, output, app = private_client
    _check(app.exception_handlers[RequestValidationError] is request_validation_error_handler)
    text, phone, latitude, longitude = _sentinels()
    with caplog.at_level(logging.DEBUG):
        response = client.post("/journeys/routes", json={
            "from": {"lat": text, "lng": longitude, phone: latitude},
            "to": {"lat": latitude, "lng": longitude}, "mode": "walk",
        })
    _no_leaks(response, output, caplog)
    _check(any(issue["field"] == "lat" for issue in response.json()["detail"]))


def test_existing_generic_signup_validation_behavior_is_preserved(private_client, caplog):
    client, output, app = private_client
    # Invalid body must never reach an admin operation/rate limiter/provider.
    app.dependency_overrides[signup_client] = lambda: None
    with caplog.at_level(logging.DEBUG):
        response = client.post("/auth/signup", json=_payload())
    _check(response.status_code == 422 and response.json() == {"detail": ELIGIBILITY_ERROR})
    for value in _sentinels():
        _check(str(value) not in response.text + output.getvalue() + caplog.text)


@pytest.mark.asyncio
async def test_unknown_paths_error_types_and_exception_messages_are_not_forwarded():
    text, phone, latitude, longitude = _sentinels()
    request = Request({"type": "http", "method": "POST", "path": "/reports", "headers": []})
    error = RequestValidationError([{"type": text, "loc": ("body", phone, str(latitude)),
                                     "msg": text, "input": _payload(), "ctx": {"error": ValueError(text)}}] * 100,
                                   body=_payload())
    response = await request_validation_error_handler(request, error)
    _check(json.loads(response.body) == {"detail": [{"field": "request", "type": "value_error"}]})
    for value in _sentinels():
        _check(str(value).encode() not in response.body)


@pytest.mark.asyncio
@pytest.mark.parametrize("route_index", range(len(PATHS)))
async def test_report_logging_middleware_never_reads_body_or_query(private_client, caplog, route_index):
    _, output, _ = private_client
    received = 0
    text, phone, latitude, longitude = _sentinels()

    async def receive():
        nonlocal received
        received += 1
        raise AssertionError("metadata_logger_must_not_read_body")

    async def endpoint(scope, receive, send):
        _check(scope["state"]["exclude_body_logging"] is True)
        _check(scope["state"]["exclude_query_logging"] is True)
        await send({"type": "http.response.start", "status": 422, "headers": []})
        await send({"type": "http.response.body", "body": b""})

    async def send(message):
        pass

    scope = {"type": "http", "method": "POST", "path": PATHS[route_index],
             "query_string": (text + phone + str(latitude) + str(longitude)).encode(),
             "headers": [], "state": {}}
    # Exercise server-side ASGI logging directly: a TestClient HTTPX URL log is
    # client-side behavior, not this server's request middleware.
    with caplog.at_level(logging.DEBUG):
        await RequestIdMiddleware(endpoint)(scope, receive, send)
    _check(received == 0)
    for value in _sentinels():
        _check(str(value) not in output.getvalue() + caplog.text)
    events = [json.loads(line) for line in output.getvalue().splitlines()]
    _check(len(events) == 1)
    _check(set(events[0]) == {"timestamp", "level", "message", "request_id", "status_code", "latency_ms", "job_name"})
    _check(events[0]["message"] == "request_completed" and events[0]["status_code"] == 422)
    _check(events[0]["job_name"] is None)


@pytest.mark.parametrize("route_index", range(len(PATHS)))
def test_report_success_status_and_stub_behavior_unchanged(private_client, route_index):
    client, _, _ = private_client
    payload = {"country": "lk", "region": "fixture-region"}
    if route_index == 0:
        payload["text"] = "[REDACTED] Fixture."
    else:
        payload["consent"] = False
    response = client.post(PATHS[route_index], json=payload)
    if route_index == 0:
        # Follow-up answers are not accepted until the feature is finished.
        _check(response.status_code == 501 and "stub" not in response.json())
    else:
        _check(response.status_code == 200 and response.json()["stub"] is True)


def test_unknown_extra_key_is_fixed_request_field(private_client, caplog):
    client, output, _ = private_client
    body = {"country": "lk", "region": "fixture-region", "text": "[REDACTED] Fixture."}
    body[_sentinels()[0]] = _payload()
    response = client.post("/reports/fixture/followup", json=body)
    _no_leaks(response, output, caplog)
    _check(response.json() == {"detail": [{"field": "request", "type": "extra_forbidden"}]})
