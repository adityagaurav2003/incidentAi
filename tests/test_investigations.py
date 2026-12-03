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


def test_background_report_persistence(client, db, account, worker):
    _, headers = account()
    incident = client.post('/api/v1/incidents', headers=headers, json={'title': 'Timeout', 'service': 'api', 'logs': 'ERROR connection timed out'}).json()
    response = client.post(f"/api/v1/incidents/{incident['id']}/investigations", headers=headers, json={})
    assert response.status_code == 202
    result = client.get('/api/v1/investigations/' + response.json()['id'], headers=headers).json()
    assert result['status'] == 'awaiting_review'
    assert result['report']['mode'] == 'live'
    assert [e['status'] for e in result['status_history']] == ['pending', 'running', 'awaiting_review']
    assert client.post(f"/api/v1/incidents/{incident['id']}/investigations", headers=headers, json={}).status_code == 409
    _, other = account('other@example.com')
    assert client.get('/api/v1/investigations/' + result['id'], headers=other).status_code == 200


def test_background_failure(client, account, worker, monkeypatch):
    _, headers = account()
    incident = client.post('/api/v1/incidents', headers=headers, json={'title': 'Test', 'service': 'api', 'logs': 'ERROR'}).json()
    monkeypatch.setattr(investigations, 'build_graph', lambda *a, **kw: (_ for _ in ()).throw(ValueError('secret-provider-error')))
    response = client.post(f"/api/v1/incidents/{incident['id']}/investigations", headers=headers, json={})
    result = client.get('/api/v1/investigations/' + response.json()['id'], headers=headers)
    assert result.json()['status'] == 'failed'
    assert 'secret-provider-error' not in result.text
