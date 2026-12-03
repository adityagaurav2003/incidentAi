from uuid import UUID

import pytest
from sqlalchemy import func, select

from app.models import Investigation, KnowledgeDocument, ReviewDecision
from app.services import knowledge
from app.services.knowledge import retrieve


def new_report(client, headers):
    incident = client.post('/api/v1/incidents', headers=headers, json={'title': 'Database timeout', 'service': 'api', 'logs': 'ERROR connection timed out'}).json()
    started = client.post(f"/api/v1/incidents/{incident['id']}/investigations", headers=headers, json={})
    assert started.status_code == 202
    return incident, started.json()


def test_approve_indexes_private_history(client, db, account, worker):
    user, headers = account()
    _, report = new_report(client, headers)
    response = client.post(f"/api/v1/investigations/{report['id']}/review", headers=headers, json={'decision': 'approve', 'notes': 'Checked metrics'})
    assert response.status_code == 200 and response.json()['status'] == 'approved'
    assert retrieve(db, 'database timeout', UUID(user['id']))
    assert db.scalar(select(func.count()).select_from(ReviewDecision)) == 1
    assert client.post(f"/api/v1/investigations/{report['id']}/review", headers=headers, json={'decision': 'reject'}).status_code == 409


def test_reject_and_unauthorized_review(client, db, account, worker):
    _, headers = account()
    incident, report = new_report(client, headers)
    _, other = account('other@example.com')
    assert client.post(f"/api/v1/investigations/{report['id']}/review", headers=headers, json={'decision': 'reject'}).json()['status'] == 'rejected'
    assert not retrieve(db, 'timeout', UUID(incident['owner_id']))


def test_revision_limits_and_context(client, db, account, worker, monkeypatch):
    from app.ai import workflow
    from report_factory import sample_report
    captured = []
    def generate(state):
        captured.append(state)
        return sample_report()
    monkeypatch.setattr(workflow, 'generate', generate)
    _, headers = account()
    _, report = new_report(client, headers)
    url = f"/api/v1/investigations/{report['id']}/review"
    assert client.post(url, headers=headers, json={'decision': 'request_revision'}).status_code == 422
    for revision in [1, 2]:
        response = client.post(url, headers=headers, json={'decision': 'request_revision', 'notes': f'Check metrics {revision}'})
        assert response.status_code == 200
        current = client.get('/api/v1/investigations/' + report['id'], headers=headers).json()
        assert current['revision_count'] == revision and current['status'] == 'awaiting_review'
    assert captured[-1]['previous_report']
    assert captured[-1]['feedback'] == 'Check metrics 2'
    assert captured[-1]['logs'] == 'ERROR connection timed out'
    assert client.post(url, headers=headers, json={'decision': 'request_revision', 'notes': 'Third'}).status_code == 409


def test_approval_index_failure_is_atomic(client, db, account, worker, monkeypatch):
    from app.services import reviews
    _, headers = account()
    _, report = new_report(client, headers)
    monkeypatch.setattr(reviews, 'index_investigation', lambda *a, **kw: (_ for _ in ()).throw(RuntimeError('provider secret')))
    response = client.post(f"/api/v1/investigations/{report['id']}/review", headers=headers, json={'decision': 'approve'})
    assert response.status_code == 503
    db.expire_all()
    assert db.get(Investigation, UUID(report['id'])).status == 'awaiting_review'
    assert db.scalar(select(func.count()).select_from(ReviewDecision)) == 0


def test_frontend_serves(client):
    assert client.get('/').status_code == 200
    assert 'Incident desk' in client.get('/').text
    assert client.get('/static/app.js').status_code == 200
    assert client.get('/api/v1/config').json()['web_search_enabled'] is False
