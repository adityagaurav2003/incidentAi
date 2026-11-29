from uuid import UUID, uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.exc import OperationalError

from app.db.session import get_db
from app.main import app
from app.models import Investigation

INCIDENT = {'title': 'Database timeout', 'service': 'orders-api', 'severity': 'high', 'logs': '2026-11-29 ERROR connection timed out'}


def test_create_get_and_isolation(client, account):
    user, headers = account()
    response = client.post('/api/v1/incidents', headers=headers, json=INCIDENT)
    assert response.status_code == 201
    item = response.json()
    assert item['owner_id'] == user['id']
    assert item['logs'] == INCIDENT['logs']
    assert client.get(f"/api/v1/incidents/{item['id']}", headers=headers).json() == item
    _, other = account('other@example.com')
    assert client.get(f"/api/v1/incidents/{item['id']}", headers=other).status_code == 404
    assert client.get('/api/v1/incidents', headers=other).json()['total'] == 0
    assert client.get(f'/api/v1/incidents/{uuid4()}', headers=headers).status_code == 404


def test_pagination_and_filters(client, db, account):
    _, headers = account()
    ids = []
    for i in range(3):
        response = client.post('/api/v1/incidents', headers=headers, json={**INCIDENT, 'title': f'Incident {i}', 'severity': 'low' if i == 0 else 'high'})
        ids.append(UUID(response.json()['id']))
    first = client.get('/api/v1/incidents?limit=2', headers=headers).json()
    last = client.get('/api/v1/incidents?limit=2&offset=2', headers=headers).json()
    assert first['total'] == last['total'] == 3
    assert len(first['items']) == 2 and len(last['items']) == 1
    assert len({x['id'] for x in first['items'] + last['items']}) == 3
    assert client.get('/api/v1/incidents?severity=high', headers=headers).json()['total'] == 2
    db.add_all([Investigation(incident_id=ids[0], status='approved'), Investigation(incident_id=ids[0], status='approved')])
    db.commit()
    assert client.get('/api/v1/incidents?status=approved', headers=headers).json()['total'] == 1
    assert client.get('/api/v1/incidents?offset=100', headers=headers).json()['items'] == []


@pytest.mark.parametrize('change', [{'title': ''}, {'service': ' '}, {'severity': 'urgent'}, {'logs': ''}, {'logs': ' '}, {'logs': 'x' * 100001}, {'description': 'x' * 10001}, {'owner_id': str(uuid4())}])
def test_invalid_incident(client, account, change):
    _, headers = account()
    response = client.post('/api/v1/incidents', headers=headers, json={**INCIDENT, **change})
    assert response.status_code == 422
    assert response.json()['error']['code'] == 'validation_error'


@pytest.mark.parametrize('query', ['limit=0', 'limit=101', 'offset=-1', 'status=unknown', 'severity=urgent'])
def test_invalid_filters(client, account, query):
    _, headers = account()
    assert client.get(f'/api/v1/incidents?{query}', headers=headers).status_code == 422


def test_unauthorized_create(client):
    assert client.post('/api/v1/incidents', json=INCIDENT).status_code == 401


def test_health_and_database_failure(client):
    assert client.get('/api/v1/health').json() == {'status': 'ok', 'database': 'ok'}
    class Unavailable:
        def execute(self, statement):
            raise OperationalError('SELECT 1', {}, Exception('private database detail'))
    app.dependency_overrides[get_db] = lambda: Unavailable()
    response = client.get('/api/v1/health')
    assert response.status_code == 503
    assert 'private database detail' not in response.text
