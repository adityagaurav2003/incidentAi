from contextlib import contextmanager
from uuid import UUID

import pytest

from app.models import Investigation
from app.services import investigations


@pytest.fixture
def worker(db, monkeypatch):
    real_run = investigations.run

    @contextmanager
    def factory():
        yield db

    monkeypatch.setattr(investigations, 'run', lambda investigation_id: real_run(investigation_id, factory))


def test_background_report_persistence(client, db, worker):
    incident = client.post(
        '/api/v1/incidents', json={'title': 'Timeout', 'service': 'api', 'logs': 'ERROR connection timed out'}
    ).json()
    response = client.post(f'/api/v1/incidents/{incident["id"]}/investigations', json={})
    assert response.status_code == 202
    result = client.get('/api/v1/investigations/' + response.json()['id']).json()
    assert result['status'] == 'awaiting_review'
    assert result['report']['mode'] == 'live'
    assert [e['status'] for e in result['status_history']] == ['pending', 'running', 'awaiting_review']
    assert client.post(f'/api/v1/incidents/{incident["id"]}/investigations', json={}).status_code == 409
    assert client.get('/api/v1/investigations/' + result['id']).status_code == 200


def test_background_failure(client, worker, monkeypatch):
    incident = client.post('/api/v1/incidents', json={'title': 'Test', 'service': 'api', 'logs': 'ERROR'}).json()
    monkeypatch.setattr(
        investigations, 'build_graph', lambda *a, **kw: (_ for _ in ()).throw(ValueError('secret-provider-error'))
    )
    response = client.post(f'/api/v1/incidents/{incident["id"]}/investigations', json={})
    result = client.get('/api/v1/investigations/' + response.json()['id'])
    assert result.json()['status'] == 'failed'
    assert 'secret-provider-error' not in result.text


def test_stale_investigation_is_recovered_and_incident_unblocked(client, db, monkeypatch):
    from datetime import datetime, timedelta, timezone

    from sqlalchemy import update

    monkeypatch.setattr(investigations, 'run', lambda investigation_id: None)
    incident = client.post('/api/v1/incidents', json={'title': 'Crash', 'service': 'api', 'logs': 'ERROR'}).json()
    stuck = client.post(f'/api/v1/incidents/{incident["id"]}/investigations', json={}).json()
    # Fresh in-flight work is still protected by the one-active-investigation rule.
    assert client.post(f'/api/v1/incidents/{incident["id"]}/investigations', json={}).status_code == 409
    # Simulate a worker that died (process restart) 30 minutes ago.
    db.execute(
        update(Investigation)
        .where(Investigation.id == UUID(stuck['id']))
        .values(status='running', updated_at=datetime.now(timezone.utc) - timedelta(minutes=30))
    )
    db.commit()
    polled = client.get('/api/v1/investigations/' + stuck['id']).json()
    assert polled['status'] == 'failed'
    assert polled['status_history'][-1]['error_code'] == 'interrupted'
    assert client.post(f'/api/v1/incidents/{incident["id"]}/investigations', json={}).status_code == 202


def test_late_result_after_recovery_is_discarded(db, monkeypatch):
    from contextlib import contextmanager

    from app.models import Incident

    incident = Incident(title='t', description='', service='api', severity='low', logs='ERROR')
    db.add(incident)
    db.flush()
    item = Investigation(incident_id=incident.id, status_history=[])
    investigations.transition(item, 'pending')
    db.add(item)
    db.commit()

    def graph(retrieve, save, search):
        class G:
            def invoke(self, *a, **kw):
                investigations.transition(item, 'failed', error_code='interrupted')  # recovered meanwhile
                db.commit()
                save({'mode': 'live'})

        return G()

    monkeypatch.setattr(investigations, 'build_graph', graph)

    @contextmanager
    def factory():
        yield db

    investigations.run(item.id, factory)
    db.refresh(item)
    assert item.status == 'failed' and item.report is None


@pytest.mark.parametrize(
    'error,code',
    [
        (type('AuthenticationError', (Exception,), {})('bad key sk-123'), 'provider_auth'),
        (type('RateLimitError', (Exception,), {})('429'), 'provider_rate_limit'),
        (type('APITimeoutError', (Exception,), {})('slow'), 'provider_timeout'),
        (ValueError('Model returned invalid structured output after two attempts'), 'invalid_model_output'),
        (type('LengthFinishReasonError', (Exception,), {})('limit'), 'output_too_long'),
        (RuntimeError('boom'), 'internal'),
    ],
)
def test_failures_are_classified_without_leaking_details(error, code):
    got_code, message = investigations.describe_failure(error)
    assert got_code == code
    assert str(error) not in message


def test_failure_is_logged_with_traceback(client, worker, monkeypatch, caplog):
    incident = client.post('/api/v1/incidents', json={'title': 'Test', 'service': 'api', 'logs': 'ERROR'}).json()
    monkeypatch.setattr(
        investigations,
        'build_graph',
        lambda *a, **kw: (_ for _ in ()).throw(
            ValueError('Model returned invalid structured output after two attempts')
        ),
    )
    with caplog.at_level('ERROR', logger='app.services.investigations'):
        response = client.post(f'/api/v1/incidents/{incident["id"]}/investigations', json={})
    record = next(r for r in caplog.records if 'failed' in r.getMessage())
    assert record.exc_info is not None
    last = client.get('/api/v1/investigations/' + response.json()['id']).json()['status_history'][-1]
    assert last['error_code'] == 'invalid_model_output'
    assert 'invalid report twice' in last['error']


@pytest.mark.parametrize(
    'body,expected', [({}, True), ({'allow_external_search': False}, False), ({'allow_external_search': True}, True)]
)
def test_official_search_runs_by_default(client, monkeypatch, body, expected):
    monkeypatch.setattr(investigations, 'run', lambda investigation_id: None)
    incident = client.post('/api/v1/incidents', json={'title': 'T', 'service': 'api', 'logs': 'ERROR'}).json()
    started = client.post(f'/api/v1/incidents/{incident["id"]}/investigations', json=body).json()
    assert started['status_history'][0]['allow_external_search'] is expected


def test_incident_context_reaches_the_model(client, worker, monkeypatch):
    from report_factory import sample_report

    from app.ai import workflow

    seen = {}
    monkeypatch.setattr(workflow, 'generate', lambda state: seen.update(state['incident']) or sample_report())
    incident = client.post(
        '/api/v1/incidents',
        json={
            'title': 'Random 401s',
            'service': 'auth-gateway',
            'severity': 'high',
            'description': 'We replaced node gw-3 this morning.',
            'logs': 'ERROR jwt ImmatureSignatureError',
        },
    ).json()
    client.post(f'/api/v1/incidents/{incident["id"]}/investigations', json={})
    assert seen == {
        'title': 'Random 401s',
        'service': 'auth-gateway',
        'severity': 'high',
        'description': 'We replaced node gw-3 this morning.',
    }
