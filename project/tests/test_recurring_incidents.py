"""API boundary and worker tests. SQL behavior is exercised by the isolated PG script."""
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import UUID

from fastapi.testclient import TestClient
from postgrest.exceptions import APIError
import pytest

from app.modules.recurrence import router as routes
from app.modules.recurrence.jobs import process_next
from app.modules.recurrence.schemas import ActionRequest
from main import create_app

ID = '00000000-0000-4000-8000-000000000001'
KEY = '00000000-0000-4000-8000-000000000002'
OFFICER = {'X-Dev-Role': 'officer'}


def pattern():
    return dict(id=ID, reference_code='RP-FICTIONAL', country='lk', region='western', grid_id='grid-A',
                incident_type='verbal_harassment', event_count=3, report_count=3, date_count=3,
                first_date='2026-12-01', last_date='2026-12-05', status='awaiting_review', priority='standard',
                qualifies=True, signature='a'*64, updated_at='2026-12-05T10:00:00Z')


@pytest.fixture
def api(monkeypatch):
    fake = Mock()
    monkeypatch.setattr(routes, 'get_admin_client', lambda **kwargs: fake)
    with TestClient(create_app()) as client:
        yield client, fake


def result(fake, data):
    fake.rpc.return_value.execute.return_value = SimpleNamespace(data=data)


def test_officer_routes_require_authentication_and_role(api):
    client, fake = api
    for path in ('/authority/patterns', f'/authority/patterns/{ID}'):
        assert client.get(path).status_code == 401
        assert client.get(path, headers={'X-Dev-Role': 'traveller'}).status_code == 403
    fake.rpc.assert_not_called()


def test_queue_passes_authenticated_officer_scope_to_database(api):
    client, fake = api
    result(fake, {'items': [pattern()]})
    response = client.get('/authority/patterns?limit=10', headers=OFFICER)
    assert response.status_code == 200 and response.headers['cache-control'] == 'no-store'
    name, args = fake.rpc.call_args.args
    assert name == 'authority_incident_patterns' and args['p_limit'] == 11 and args['p_after_id'] is None
    assert UUID(args['p_officer_id'])
    assert 'owner_hash' not in response.text and 'summary' not in response.text


def test_detail_returns_processed_summary_but_no_raw_text_or_identity(api):
    client, fake = api
    detail = dict(**pattern(), reports=[dict(report_id=KEY, reference_code='SS-FICTIONAL',
        incident_date='2026-12-01', time_period='night', severity='medium', summary='A fictional summary.',
        case_id=None, eligible=True, event_key='2026-12-01:night', excluded=False)], actions=[])
    result(fake, detail)
    response = client.get(f'/authority/patterns/{ID}', headers=OFFICER)
    assert response.status_code == 200
    for forbidden in ('owner_hash', 'english_text', 'redacted_source_text', 'identity', 'agent_trace'):
        assert forbidden not in response.text


def test_action_requires_key_and_passes_snapshot(api):
    client, fake = api
    payload = {'action': 'confirm', 'reason': 'Fictional review.', 'signature': 'a'*64}
    assert client.post(f'/authority/patterns/{ID}/actions', headers=OFFICER, json=payload).status_code == 422
    result(fake, dict(**pattern(), reports=[], actions=[]))
    response = client.post(f'/authority/patterns/{ID}/actions', json=payload,
        headers={**OFFICER, 'Idempotency-Key': KEY})
    assert response.status_code == 200
    args = fake.rpc.call_args.args[1]
    assert args['p_signature'] == 'a'*64 and args['p_key'] == KEY and args['p_report'] is None


def test_cursor_pagination_and_invalid_cursor_boundary(api):
    client, fake = api
    second = {**pattern(), 'id': KEY}
    result(fake, {'items': [pattern(), second]})
    response = client.get('/authority/patterns?limit=1', headers=OFFICER)
    assert response.status_code == 200 and len(response.json()['items']) == 1
    cursor = response.json()['next_cursor']
    assert cursor
    result(fake, {'items': []})
    assert client.get('/authority/patterns?cursor='+cursor, headers=OFFICER).status_code == 200
    assert fake.rpc.call_args.args[1]['p_after_id'] == ID
    fake.reset_mock()
    assert client.get('/authority/patterns?cursor=invalid', headers=OFFICER).status_code == 422
    fake.rpc.assert_not_called()


def test_timeline_pagination_does_not_truncate_aggregate_counts(api):
    client, fake = api
    rows = [dict(report_id=report, reference_code='SS-FICTIONAL', incident_date='2026-12-01',
        time_period='night', severity='medium', summary='Fictional summary.', case_id=None,
        eligible=True, event_key='day:night', excluded=False) for report in [ID, KEY]]
    result(fake, dict(**pattern(), reports=rows, actions=[]))
    response = client.get(f'/authority/patterns/{ID}?limit=1', headers=OFFICER)
    assert response.status_code == 200 and len(response.json()['reports']) == 1
    assert response.json()['event_count'] == 3 and response.json()['reports_next_cursor']


def test_officer_reason_masks_supported_identifiers(api):
    client, fake = api
    result(fake, dict(**pattern(), reports=[], actions=[]))
    response = client.post(f'/authority/patterns/{ID}/actions',
        json={'action':'confirm','reason':'Contact 0770000000.','signature':'a'*64},
        headers={**OFFICER,'Idempotency-Key':KEY})
    assert response.status_code == 200
    assert '0770000000' not in fake.rpc.call_args.args[1]['p_reason']


@pytest.mark.parametrize('values', [
    {'action': 'same_event'}, {'action': 'same_event', 'report_id': ID},
    {'action': 'confirm', 'report_id': ID}, {'action': 'exclude_report'},
    {'action': 'raise_priority', 'target_report_id': ID},
])
def test_invalid_report_action_arguments_are_rejected(values):
    with pytest.raises(ValueError):
        ActionRequest.model_validate({'reason': 'Review.', 'signature': 'a'*64, **values})


@pytest.mark.parametrize('code,status', [('case_not_found',404),('no_jurisdiction',403),
    ('pattern_changed',409),('threshold_not_met',409),('idempotency_conflict',409),('private diagnostics',503)])
def test_database_errors_are_sanitized(api, code, status):
    client, fake = api
    fake.rpc.return_value.execute.side_effect = APIError(dict(message=code, code='P0001', details='private data', hint=None))
    response = client.get('/authority/patterns', headers=OFFICER)
    assert response.status_code == status
    assert 'private' not in response.text and 'P0001' not in response.text


def test_public_warning_has_only_area_metadata_and_no_cache(api):
    client, fake = api
    warning = dict(id=ID, country='lk', region='western', grid_id='grid-A', incident_type='stalking',
                   latitude=6.9, longitude=79.8, window_days=30)
    result(fake, {'items': [warning]})
    response = client.get('/recurring-incidents?country=lk')
    assert response.status_code == 200 and response.headers['cache-control'] == 'no-store'
    assert response.json() == {'items': [warning]}
    assert fake.rpc.call_args.args == ('public_incident_patterns', {'p_country':'lk','p_region':None})


def test_public_schema_rejects_private_fields():
    from app.modules.recurrence.schemas import Warnings
    with pytest.raises(ValueError):
        Warnings.model_validate({'items':[{'report_id': ID}]})


def test_worker_handles_processed_empty_and_failure_without_narrative_logs(monkeypatch):
    from app.modules.recurrence import jobs
    logger = Mock()
    monkeypatch.setattr(jobs, 'log', logger)
    fake = Mock()
    result(fake, {'processed': False})
    assert process_next(client_factory=lambda: fake) is False
    result(fake, {'processed': True, 'failed': True})
    assert process_next(client_factory=lambda: fake) is True
    logger.warning.assert_called_once_with('recurrence_job_failed')
    result(fake, None)
    with pytest.raises(RuntimeError, match='recurrence_invalid_result'):
        process_next(client_factory=lambda: fake)
