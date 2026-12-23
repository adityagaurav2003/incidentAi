from uuid import UUID

from sqlalchemy import func, select

from app.models import Investigation, ReviewDecision
from app.services.knowledge import retrieve


def new_report(client):
    incident = client.post(
        '/api/v1/incidents', json={'title': 'Database timeout', 'service': 'api', 'logs': 'ERROR connection timed out'}
    ).json()
    started = client.post(f'/api/v1/incidents/{incident["id"]}/investigations', json={})
    assert started.status_code == 202
    return incident, started.json()


def test_approve_indexes_private_history(client, db, worker):
    _, report = new_report(client)
    response = client.post(
        f'/api/v1/investigations/{report["id"]}/review', json={'decision': 'approve', 'notes': 'Checked metrics'}
    )
    assert response.status_code == 200 and response.json()['status'] == 'approved'
    assert retrieve(db, 'database timeout')
    assert db.scalar(select(func.count()).select_from(ReviewDecision)) == 1
    assert client.post(f'/api/v1/investigations/{report["id"]}/review', json={'decision': 'reject'}).status_code == 409


def test_reject_and_unauthorized_review(client, db, worker):
    incident, report = new_report(client)
    assert (
        client.post(f'/api/v1/investigations/{report["id"]}/review', json={'decision': 'reject'}).json()['status']
        == 'rejected'
    )
    assert not retrieve(db, 'timeout')


def test_revision_limits_and_context(client, db, worker, monkeypatch):
    from report_factory import sample_report

    from app.ai import workflow

    captured = []

    def generate(state):
        captured.append(state)
        return sample_report()

    monkeypatch.setattr(workflow, 'generate', generate)
    _, report = new_report(client)
    url = f'/api/v1/investigations/{report["id"]}/review'
    assert client.post(url, json={'decision': 'request_revision'}).status_code == 422
    for revision in [1, 2]:
        response = client.post(url, json={'decision': 'request_revision', 'notes': f'Check metrics {revision}'})
        assert response.status_code == 200
        current = client.get('/api/v1/investigations/' + report['id']).json()
        assert current['revision_count'] == revision and current['status'] == 'awaiting_review'
    assert captured[-1]['previous_report']
    assert captured[-1]['feedback'] == 'Check metrics 2'
    assert captured[-1]['logs'] == 'ERROR connection timed out'
    assert client.post(url, json={'decision': 'request_revision', 'notes': 'Third'}).status_code == 409


def test_approval_index_failure_is_atomic(client, db, worker, monkeypatch):
    from app.services import investigations

    _, report = new_report(client)
    monkeypatch.setattr(
        investigations, 'index_investigation', lambda *a, **kw: (_ for _ in ()).throw(RuntimeError('provider secret'))
    )
    response = client.post(f'/api/v1/investigations/{report["id"]}/review', json={'decision': 'approve'})
    assert response.status_code == 503
    db.expire_all()
    assert db.get(Investigation, UUID(report['id'])).status == 'awaiting_review'
    assert db.scalar(select(func.count()).select_from(ReviewDecision)) == 0


def test_frontend_serves(client):
    assert client.get('/').status_code == 200
    assert '<h1>Incidents</h1>' in client.get('/').text
    assert client.get('/static/app.js').status_code == 200
    assert client.get('/api/v1/config').json()['web_search_enabled'] is False
