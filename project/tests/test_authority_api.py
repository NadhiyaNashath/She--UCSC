"""Owner C: authority console API with mocked storage only; never connects to Supabase.

Database behaviour itself (jurisdiction, append-only log, cascade, minimum counts) is checked against the
real migrations by scripts/test_authority_console.mjs.
"""

from collections.abc import Iterator
from datetime import datetime
import logging
import re
from types import SimpleNamespace
from uuid import UUID

from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from postgrest.exceptions import APIError
import pytest

from app.core.auth import CurrentUser
from app.modules.authority import repository as repo
from app.modules.authority import router as authority_router
from app.modules.authority.service import decode_cursor, encode_cursor
from app.shared.schemas.hotspots import HotspotArea, HotspotQuery
from main import create_app

CASE = "00000000-0000-4000-8000-0000000000c1"
REPORTER = "00000000-0000-4000-8000-0000000000b1"
KEY = "00000000-0000-4000-8000-0000000000d1"
OFFICER = {"X-Dev-Role": "officer"}
LIST_ROUTES = {"/authority/cases", "/authority/hotspots", "/authority/actions", "/authority/all/cases",
               "/authority/all/hotspots", "/authority/patterns"}


def case_row(**changes):
    """Shape returned by authority_list_cases / authority_get_case (migration 015)."""
    row = {
        "id": CASE, "reference_code": "SS-FICT0001", "country": "lk", "region": "western", "state": "open",
        "priority": "high", "reason": "red_flag", "analysis_state": "completed", "incident_type": "stalking",
        "severity": "high", "confidence": 0.82, "red_flags": ["in_danger_now"],
        "missing_details": ["offender_description"], "summary_en": "Fictional AI summary.", "subject": "me",
        "location_kind": "coarse_point", "district_id": None, "grid_id": "fictional-grid-1",
        "cell_latitude": 6.9335, "cell_longitude": 79.8505,
        "time_period": "night", "incident_date": "2026-11-20", "received_at": "2026-11-21T10:00:00+00:00",
        "language": "en", "created_at": "2026-11-21T10:05:00+00:00", "updated_at": "2026-11-21T10:05:00+00:00",
        "in_jurisdiction": True,
    }
    row.update(changes)
    return row


def assert_no_report_text_or_traces(value):
    """Check the entire serialized response, including nested action history."""
    forbidden = {"redacted_text", "redacted_source_text", "english_text", "raw_text", "report_text",
                 "trace", "traces", "agent_messages", "owner_hash", "identity_user_id"}
    if isinstance(value, dict):
        assert forbidden.isdisjoint(value)
        for nested in value.values():
            assert_no_report_text_or_traces(nested)
    elif isinstance(value, list):
        for nested in value:
            assert_no_report_text_or_traces(nested)


def action_row(**changes):
    row = {"id": "00000000-0000-4000-8000-0000000000e1", "case_id": CASE, "reference_code": "SS-FICT0001",
           "country": "lk", "region": "western",
           "decision": "request_info", "reason": "Fictional reason.", "officer_email": "demo@example.invalid",
           "recorded_at": "2026-11-22T08:00:00+00:00"}
    row.update(changes)
    return row


class FakeClient:
    """Records calls and returns queued results; unexpected access fails the test."""

    def __init__(self):
        self.calls: list[tuple[str, dict]] = []
        self.results: list = []
        self.users: dict[str, object] = {}
        self.auth = SimpleNamespace(admin=SimpleNamespace(get_user_by_id=self._user))

    def rpc(self, name, args):
        self.calls.append((name, dict(args)))
        return self

    def execute(self):
        if not self.results:
            raise AssertionError("unexpected database access")
        value = self.results.pop(0)
        if isinstance(value, Exception):
            raise value
        return SimpleNamespace(data=value)

    def _user(self, uid):
        value = self.users[uid]
        if isinstance(value, Exception):
            raise value
        return SimpleNamespace(user=value)


@pytest.fixture
def fake(monkeypatch) -> FakeClient:
    def blocked():
        raise AssertionError("real database access forbidden")
    monkeypatch.setattr(repo, "get_admin_client", blocked)
    client = FakeClient()
    monkeypatch.setattr(authority_router, "build_repository",
                        lambda user: repo.AuthorityRepository(user, client=client))
    return client


@pytest.fixture
def api(monkeypatch, fake) -> Iterator[TestClient]:
    monkeypatch.setenv("APP_ENV", "dev")
    with TestClient(create_app()) as connection:
        yield connection


def database_error(message: str, code: str = "P0001") -> APIError:
    return APIError({"message": message, "code": code, "details": "fictional detail", "hint": None})


# Route rules -----------------------------------------------------------------------------------------------

def _dependants(route: APIRoute):
    pending, seen = [route.dependant], set()
    while pending:
        dependency = pending.pop()
        if id(dependency) in seen:
            continue
        seen.add(id(dependency))
        yield dependency
        pending.extend(dependency.dependencies)


def test_authority_routes_take_only_limit_and_cursor_and_opaque_ids():
    """reporting-contract section 21: list routes may declare only limit and cursor, including dependencies."""
    routes = [route for route in create_app().routes
              if isinstance(route, APIRoute) and route.path.startswith("/authority")]
    if {route.path for route in routes if "GET" in route.methods} != LIST_ROUTES | {"/authority/cases/{case_id}", "/authority/patterns/{pattern_id}"}:
        raise AssertionError("authority_route_inventory_changed")
    for route in routes:
        if set(re.findall(r"\{([^}:]+)(?::[^}]+)?\}", route.path)) - {"case_id", "pattern_id"}:
            raise AssertionError("authority_path_parameter_must_be_opaque_id")
        allowed = {"limit", "cursor"} if route.path in LIST_ROUTES | {"/authority/patterns/{pattern_id}"} and "GET" in route.methods else set()
        for dependency in _dependants(route):
            if {param.name for param in dependency.query_params} - allowed:
                raise AssertionError("authority_query_parameter_not_allowed")
        if not any(getattr(dependency.call, "__name__", "") == "check_role" for dependency in _dependants(route)):
            raise AssertionError("authority_route_without_role_check")


def test_scope_cannot_be_chosen_by_the_caller(api, fake):
    fake.results.append([])
    response = api.get("/authority/cases?country=lk&region=other-fictional-region", headers=OFFICER)
    assert response.status_code == 200
    name, args = fake.calls[0]
    assert name == "authority_list_cases"
    assert "p_country" not in args and "p_region" not in args
    assert args["p_officer_id"] == str(UUID(int=1))


@pytest.mark.parametrize("path", ["/authority/cases?limit=0", "/authority/cases?limit=101",
                                  "/authority/actions?cursor=not-a-cursor", "/authority/cases/not-a-uuid"])
def test_bad_paging_and_ids_are_rejected_without_storage_access(api, fake, path):
    assert api.get(path, headers=OFFICER).status_code == 422
    assert fake.calls == []


def test_cursor_is_opaque_and_strict():
    moment, record = decode_cursor(encode_cursor(datetime.fromisoformat("2026-11-21T10:05:00.123456+00:00"), UUID(CASE)))
    assert record == UUID(CASE) and moment.microsecond == 123456
    for bad in ("", "x" * 201, encode_cursor(moment, record) + "A", "MjAyNi0xMS0yMQ"):
        with pytest.raises(repo.AuthorityError):
            decode_cursor(bad)


# Cases -----------------------------------------------------------------------------------------------------

def test_cases_page_with_next_cursor_and_no_report_content(api, fake):
    second = case_row(id="00000000-0000-4000-8000-0000000000c2", created_at="2026-11-20T09:00:00+00:00",
                      location_kind="district", district_id="colombo", grid_id=None,
                      cell_latitude=None, cell_longitude=None)
    fake.results.append([case_row(), second])
    response = api.get("/authority/cases?limit=1", headers=OFFICER)
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert body["stub"] is False and len(body["cases"]) == 1
    assert_no_report_text_or_traces(body)
    item = body["cases"][0]
    assert item["area"] == {"kind": "coarse_point", "grid_id": "fictional-grid-1",
                            "centre": {"lat": 6.9335, "lng": 79.8505}}
    assert item["escalated_at"] == "2026-11-21T10:05:00Z"
    assert item["status"] == "open" and item["reason"] == "red_flag" and item["analysis"] == "completed"
    assert item["summary"] == "Fictional AI summary." and item["confidence"] == 0.82
    assert item["reference_code"] == "SS-FICT0001" and item["red_flags"] == ["in_danger_now"]
    assert "identity" not in item and "report_id" not in item and "summary_en" not in item
    assert fake.calls[0][1]["p_limit"] == 2  # one extra row tells whether another page exists

    fake.results.append([second])
    next_page = api.get(f"/authority/cases?limit=1&cursor={body['next_cursor']}", headers=OFFICER).json()
    assert next_page["next_cursor"] is None
    assert next_page["cases"][0]["area"] == {"kind": "district", "district_id": "colombo"}
    args = fake.calls[1][1]
    assert args["p_after_id"] == CASE and args["p_after_created"].startswith("2026-11-21T10:05:00")


@pytest.mark.parametrize("path", ["/authority/cases", "/authority/all/cases", f"/authority/cases/{CASE}"])
@pytest.mark.parametrize("private_field", ["redacted_text", "redacted_source_text", "english_text", "trace", "traces"])
def test_unexpected_report_text_from_storage_is_never_passed_on(api, fake, path, private_field):
    sentinel = "PRIVATE_REPORT_OR_TRACE_SENTINEL"
    fake.results.append([case_row(**{private_field: sentinel})])
    if path.endswith(CASE):
        fake.results.append([])  # detail reads its own action history
    response = api.get(path, headers=OFFICER)
    assert response.status_code == 503
    assert sentinel not in response.text
    assert_no_report_text_or_traces(response.json())


def test_anonymous_case_detail_with_history(api, fake):
    fake.results += [[case_row(identity_user_id=None)], [action_row()]]
    response = api.get(f"/authority/cases/{CASE}", headers=OFFICER)
    assert response.status_code == 200, response.text
    body = response.json()
    assert_no_report_text_or_traces(body)
    assert body["identity"] == {"state": "anonymous"}
    assert body["actions"][0]["officer"] == "demo@example.invalid"
    assert fake.calls[1] == ("authority_list_actions", {
        "p_officer_id": str(UUID(int=1)), "p_limit": 100, "p_after_recorded": None, "p_after_id": None,
        "p_case_id": CASE})


def test_consented_identity_is_resolved_at_view_time_and_its_id_never_returned(api, fake):
    fake.results += [[case_row(identity_user_id=REPORTER)], []]
    fake.users[REPORTER] = SimpleNamespace(email="reporter@example.invalid", user_metadata={"display_name": " Sample "})
    body = api.get(f"/authority/cases/{CASE}", headers=OFFICER).json()
    assert_no_report_text_or_traces(body)
    assert body["identity"] == {"state": "shared", "name": "Sample", "email": "reporter@example.invalid"}
    assert REPORTER not in str(body)


def test_identity_lookup_failure_is_not_shown_as_anonymous(api, fake, caplog):
    fake.results += [[case_row(identity_user_id=REPORTER)], []]
    fake.users[REPORTER] = RuntimeError("fictional upstream body reporter@example.invalid")
    with caplog.at_level(logging.WARNING):
        response = api.get(f"/authority/cases/{CASE}", headers=OFFICER)
    assert response.status_code == 503
    assert "reporter@example.invalid" not in response.text + caplog.text


def test_failed_analysis_case_has_no_summary_but_still_reaches_an_officer(api, fake):
    failed = case_row(reason="analysis_failed", analysis_state="failed", incident_type=None, severity=None,
                      confidence=None, red_flags=None, missing_details=None, summary_en=None, priority="standard")
    fake.results.append([failed])
    item = api.get("/authority/cases", headers=OFFICER).json()["cases"][0]
    assert item["analysis"] == "failed" and item["summary"] is None and item["incident_type"] is None
    assert item["red_flags"] == [] and item["missing_details"] == []


@pytest.mark.parametrize("change", [{"incident_type": "following"}, {"state": "pending"}, {"reason": "disputed"},
                                    {"red_flags": ["fictional_flag"]}, {"confidence": 1.5}])
def test_values_outside_the_analysis_vocabulary_are_refused(api, fake, change):
    fake.results.append([case_row(**change)])
    assert api.get("/authority/cases", headers=OFFICER).status_code == 503


def test_whole_country_view_is_a_fixed_route_and_marks_cases_outside_the_area(api, fake):
    fake.results.append([case_row(id="00000000-0000-4000-8000-0000000000c9", region="southern", in_jurisdiction=False)])
    response = api.get("/authority/all/cases", headers=OFFICER)
    assert response.status_code == 200, response.text
    assert response.json()["cases"][0]["in_jurisdiction"] is False
    assert fake.calls[0][1]["p_everywhere"] is True
    fake.results.append([])
    api.get("/authority/cases", headers=OFFICER)
    assert fake.calls[1][1]["p_everywhere"] is False


def test_a_case_outside_the_area_is_readable_without_identity(api, fake):
    fake.results += [[case_row(region="southern", in_jurisdiction=False, identity_user_id=None)], []]
    body = api.get(f"/authority/cases/{CASE}", headers=OFFICER).json()
    assert body["in_jurisdiction"] is False and body["identity"] == {"state": "anonymous"}


def test_identity_for_a_case_outside_the_area_is_refused_if_storage_ever_sends_it(api, fake):
    fake.results.append([case_row(region="southern", in_jurisdiction=False, identity_user_id=REPORTER)])
    fake.users[REPORTER] = SimpleNamespace(email="reporter@example.invalid", user_metadata={})
    response = api.get(f"/authority/cases/{CASE}", headers=OFFICER)
    assert response.status_code == 503
    assert "reporter@example.invalid" not in response.text


def test_a_decision_outside_the_area_is_refused(api, fake):
    fake.results.append(database_error("outside_jurisdiction"))
    response = api.post(f"/authority/cases/{CASE}/actions", headers={**OFFICER, "Idempotency-Key": KEY},
                        json={"decision": "confirm", "reason": "Fictional reason."})
    assert response.status_code == 403
    assert response.json()["detail"] == authority_router.MESSAGES["outside_jurisdiction"]


def test_case_outside_jurisdiction_is_not_found(api, fake):
    fake.results.append([])
    assert api.get(f"/authority/cases/{CASE}", headers=OFFICER).status_code == 404


@pytest.mark.parametrize("message,status", [("no_jurisdiction", 403), ("case_not_found", 404),
                                            ("invalid_input", 422), ("something_else", 503)])
def test_storage_errors_are_fixed_messages(api, fake, caplog, message, status):
    fake.results.append(database_error(message))
    with caplog.at_level(logging.WARNING):
        response = api.get("/authority/cases", headers=OFFICER)
    assert response.status_code == status
    assert "fictional detail" not in response.text + caplog.text
    assert response.json()["detail"] in authority_router.MESSAGES.values()


def test_traveller_and_missing_token_never_reach_storage(api, fake):
    assert api.get("/authority/cases").status_code == 401
    assert api.get("/authority/cases", headers={"X-Dev-Role": "traveller"}).status_code == 403
    assert fake.calls == []
    with pytest.raises(repo.AuthorityError):
        repo.AuthorityRepository(CurrentUser(id=UUID(int=2), email="t@example.invalid", role="traveller"))


# Actions ---------------------------------------------------------------------------------------------------

def _recorded(**changes):
    row = {**action_row(decision="confirm"), "case_state": "confirmed", "replayed": False}
    row.update(changes)
    return row


def test_record_action_masks_contact_details_and_sends_only_server_scope(api, fake):
    fake.results.append(_recorded(reason="Called [PHONE_1] and wrote to [EMAIL_1]."))
    response = api.post(f"/authority/cases/{CASE}/actions", headers={**OFFICER, "Idempotency-Key": KEY},
                        json={"decision": "confirm", "reason": "  Called 0771234567 and wrote to someone@example.com. "})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["case_status"] == "confirmed" and body["stub"] is False and body["replayed"] is False
    assert "case_state" not in body and body["reference_code"] == "SS-FICT0001"
    name, args = fake.calls[0]
    assert name == "authority_record_action"
    assert args["p_reason"] == "Called [PHONE_1] and wrote to [EMAIL_1]."
    assert body["reason"] == args["p_reason"]
    assert "0771234567" not in response.text and "someone@example.com" not in response.text
    assert "0771234567" not in str(args) and "someone@example.com" not in str(args)
    assert args["p_officer_email"] == "demo@example.invalid" and args["p_idempotency_key"] == KEY
    assert re.fullmatch(r"[0-9a-f]{64}", args["p_payload_digest"])
    assert set(args) == {"p_officer_id", "p_officer_email", "p_case_id", "p_decision", "p_reason",
                         "p_idempotency_key", "p_payload_digest"}


def test_same_request_has_same_digest_so_a_retry_replays(api, fake):
    fake.results += [_recorded(), _recorded(replayed=True)]
    request = {"decision": "confirm", "reason": "Fictional reason."}
    headers = {**OFFICER, "Idempotency-Key": KEY}
    first = api.post(f"/authority/cases/{CASE}/actions", headers=headers, json=request)
    second = api.post(f"/authority/cases/{CASE}/actions", headers=headers, json={**request, "reason": " Fictional reason. "})
    assert second.json()["replayed"] is True and first.status_code == 200
    assert fake.calls[0][1]["p_payload_digest"] == fake.calls[1][1]["p_payload_digest"]


@pytest.mark.parametrize("key", [None, "not-a-uuid", KEY.upper()])
def test_record_action_requires_a_canonical_idempotency_key(api, fake, key):
    headers = OFFICER if key is None else {**OFFICER, "Idempotency-Key": key}
    response = api.post(f"/authority/cases/{CASE}/actions", headers=headers,
                        json={"decision": "dismiss", "reason": "Fictional reason."})
    assert response.status_code == 422
    assert fake.calls == []


@pytest.mark.parametrize("message,status", [("case_closed", 409), ("idempotency_conflict", 409),
                                            ("case_not_found", 404), ("no_jurisdiction", 403)])
def test_record_action_conflicts(api, fake, message, status):
    fake.results.append(database_error(message))
    response = api.post(f"/authority/cases/{CASE}/actions", headers={**OFFICER, "Idempotency-Key": KEY},
                        json={"decision": "dismiss", "reason": "Fictional reason."})
    assert response.status_code == status
    assert response.headers["cache-control"] == "no-store"


def test_reason_that_is_only_masked_still_has_content(api, fake):
    fake.results.append(_recorded(reason="[PHONE_1]"))
    response = api.post(f"/authority/cases/{CASE}/actions", headers={**OFFICER, "Idempotency-Key": KEY},
                        json={"decision": "confirm", "reason": "0771234567"})
    assert response.status_code == 200
    assert fake.calls[0][1]["p_reason"] == "[PHONE_1]"


def test_action_log_pages(api, fake):
    rows = [action_row(id=f"00000000-0000-4000-8000-0000000000e{i}") for i in range(1, 4)]
    fake.results.append(rows)
    body = api.get("/authority/actions?limit=2", headers=OFFICER).json()
    assert [entry["id"] for entry in body["actions"]] == [rows[0]["id"], rows[1]["id"]]
    assert body["next_cursor"] and decode_cursor(body["next_cursor"])[1] == UUID(rows[1]["id"])


# Hotspots --------------------------------------------------------------------------------------------------

def area(area_id: str, count: int = 5) -> HotspotArea:
    return HotspotArea(id=area_id, center={"lat": 6.93, "lng": 79.85}, radius_m=650, report_count=count,
                       intensity=0.7, incident_categories=["UNWANTED_FOLLOWING"])


class FakeSource:
    """Stands in for the hotspots module's HotspotSource (app.state.hotspot_source)."""

    def __init__(self, by_region=None, error=None):
        self.queries: list[HotspotQuery] = []
        self.by_region = by_region or {}
        self.error = error

    async def __call__(self, query: HotspotQuery) -> list[HotspotArea]:
        self.queries.append(query)
        if self.error:
            raise self.error
        return self.by_region.get(query.region, [])


SCOPE = {"jurisdictions": [{"country": "lk", "region": "western"}, {"country": "lk", "region": "central"}],
         "countries": ["lk"],
         "district_totals": [{"country": "lk", "region": "western", "district_id": "gampaha", "report_count": 4}]}


def test_hotspots_are_the_published_areas_for_each_jurisdiction(api, fake):
    source = FakeSource({"western": [area("hotspot-1", 4)], "central": [area("hotspot-1", 9)]})
    api.app.state.hotspot_source = source
    fake.results.append(SCOPE)
    response = api.get("/authority/hotspots", headers=OFFICER)
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert body["stub"] is False and body["window_days"] == 30
    assert [(a["id"], a["region"], a["report_count"]) for a in body["areas"]] == [
        ("central/hotspot-1", "central", 9), ("western/hotspot-1", "western", 4)]
    assert body["areas"][0]["incident_categories"] == ["UNWANTED_FOLLOWING"]
    assert body["district_totals"][0]["district_id"] == "gampaha"
    assert sorted((q.country, q.region, q.time_period, q.window_days) for q in source.queries) == [
        ("lk", "central", "all", 30), ("lk", "western", "all", 30)]
    assert fake.calls == [("authority_map_scope", {"p_officer_id": str(UUID(int=1)), "p_everywhere": False})]
    assert body["scope"] == "mine" and all(a["in_jurisdiction"] for a in body["areas"])


def test_hotspots_without_jurisdiction_never_read_areas(api, fake):
    source = FakeSource()
    api.app.state.hotspot_source = source
    fake.results.append(database_error("no_jurisdiction"))
    assert api.get("/authority/hotspots", headers=OFFICER).status_code == 403
    assert source.queries == []


def test_hotspot_source_failure_is_a_fixed_503(api, fake, caplog):
    api.app.state.hotspot_source = FakeSource(error=RuntimeError("fictional upstream detail"))
    fake.results.append(SCOPE)
    with caplog.at_level(logging.WARNING):
        response = api.get("/authority/hotspots", headers=OFFICER)
    assert response.status_code == 503
    assert "fictional upstream detail" not in response.text + caplog.text


def test_district_totals_under_three_are_never_published(api, fake):
    api.app.state.hotspot_source = FakeSource()
    fake.results.append({**SCOPE, "district_totals": [{**SCOPE["district_totals"][0], "report_count": 2}]})
    assert api.get("/authority/hotspots", headers=OFFICER).status_code == 503


def test_hotspots_need_the_injected_source(api, fake):
    api.app.state.hotspot_source = None
    fake.results.append(SCOPE)
    assert api.get("/authority/hotspots", headers=OFFICER).status_code == 503


def test_whole_country_hotspots_ask_for_every_region_and_mark_the_officer_area(api, fake):
    source = FakeSource({"western": [area("hotspot-1", 4)], "uva": [area("hotspot-1", 7)]})
    api.app.state.hotspot_source = source
    fake.results.append({**SCOPE, "district_totals": [
        {"country": "lk", "region": "uva", "district_id": "badulla", "report_count": 5}]})
    body = api.get("/authority/all/hotspots", headers=OFFICER).json()
    assert body["scope"] == "all"
    assert fake.calls == [("authority_map_scope", {"p_officer_id": str(UUID(int=1)), "p_everywhere": True})]
    # Every reporting region in the country configuration, not only the officer's own.
    assert {q.region for q in source.queries} == {"western", "central", "southern", "northern", "eastern",
                                                  "north-western", "north-central", "uva", "sabaragamuwa"}
    assert [(a["region"], a["in_jurisdiction"]) for a in body["areas"]] == [("uva", False), ("western", True)]
    assert body["district_totals"][0]["in_jurisdiction"] is False


def test_a_grid_cell_case_without_its_cell_centre_is_refused(api, fake):
    """A coarse case must arrive with its grid cell centre; never guessed, never silently left off the map."""
    fake.results.append([case_row(cell_latitude=None, cell_longitude=None)])
    assert api.get("/authority/cases", headers=OFFICER).status_code == 503
