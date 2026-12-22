from uuid import UUID, uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.exc import OperationalError

from app.db import get_db
from app.main import app
from app.models import Investigation

INCIDENT = {
    'title': 'Database timeout',
    'service': 'orders-api',
    'severity': 'high',
    'logs': '2026-11-29 ERROR connection timed out',
}


def test_create_and_get(client):
    response = client.post('/api/v1/incidents', json=INCIDENT)
    assert response.status_code == 201
    item = response.json()
    assert 'owner_id' not in item
    assert item['logs'] == INCIDENT['logs']
    assert client.get(f'/api/v1/incidents/{item["id"]}').json() == item
    assert client.get(f'/api/v1/incidents/{item["id"]}').status_code == 200
    assert client.get('/api/v1/incidents').json()['total'] == 1
    assert client.get(f'/api/v1/incidents/{uuid4()}').status_code == 404


def test_delete_incident_cascades_related_records(client, db):
    from app.models import DocumentChunk, KnowledgeDocument, ReviewDecision

    incident = client.post('/api/v1/incidents', json=INCIDENT).json()
    investigation = Investigation(incident_id=UUID(incident['id']), status='rejected')
    db.add(investigation)
    db.flush()
    document = KnowledgeDocument(
        title='Old evidence', source='incident history', content_hash='a' * 64, incident_id=UUID(incident['id'])
    )
    db.add(document)
    db.flush()
    chunk = DocumentChunk(document_id=document.id, content='old history', embedding=None, chunk_metadata={})
    db.add(chunk)
    db.add(ReviewDecision(investigation_id=investigation.id, decision='reject', notes=''))
    db.commit()

    response = client.delete(f'/api/v1/incidents/{incident["id"]}')
    assert response.status_code == 204
    assert client.get(f'/api/v1/incidents/{incident["id"]}').status_code == 404
    # Query the database rather than the session's pre-delete identity cache.
    assert db.scalar(select(Investigation).where(Investigation.id == investigation.id)) is None
    assert db.scalar(select(KnowledgeDocument).where(KnowledgeDocument.id == document.id)) is None
    assert db.scalar(select(DocumentChunk).where(DocumentChunk.id == chunk.id)) is None
    assert db.scalar(select(ReviewDecision).where(ReviewDecision.investigation_id == investigation.id)) is None


def test_pagination_and_filters(client, db):
    ids = []
    for i in range(3):
        response = client.post(
            '/api/v1/incidents', json={**INCIDENT, 'title': f'Incident {i}', 'severity': 'low' if i == 0 else 'high'}
        )
        ids.append(UUID(response.json()['id']))
    first = client.get('/api/v1/incidents?limit=2').json()
    last = client.get('/api/v1/incidents?limit=2&offset=2').json()
    assert first['total'] == last['total'] == 3
    assert len(first['items']) == 2 and len(last['items']) == 1
    assert len({x['id'] for x in first['items'] + last['items']}) == 3
    assert client.get('/api/v1/incidents?severity=high').json()['total'] == 2
    db.add_all(
        [Investigation(incident_id=ids[0], status='approved'), Investigation(incident_id=ids[0], status='approved')]
    )
    db.commit()
    assert client.get('/api/v1/incidents?status=approved').json()['total'] == 1
    assert client.get('/api/v1/incidents?offset=100').json()['items'] == []


@pytest.mark.parametrize(
    'change',
    [
        {'title': ''},
        {'service': ' '},
        {'severity': 'urgent'},
        {'logs': ''},
        {'logs': ' '},
        {'logs': 'x' * 100001},
        {'description': 'x' * 10001},
        {'owner_id': str(uuid4())},
        {'unknown_field': 1},
    ],
)
def test_invalid_incident(client, change):
    response = client.post('/api/v1/incidents', json={**INCIDENT, **change})
    assert response.status_code == 422
    assert response.json()['error']['code'] == 'validation_error'


@pytest.mark.parametrize('query', ['limit=0', 'limit=101', 'offset=-1', 'status=unknown', 'severity=urgent'])
def test_invalid_filters(client, query):
    assert client.get(f'/api/v1/incidents?{query}').status_code == 422


def test_unauthorized_create(client):
    assert client.post('/api/v1/incidents', json=INCIDENT).status_code == 201


def test_health_and_database_failure(client):
    assert client.get('/api/v1/health').json() == {'status': 'ok', 'database': 'ok'}

    class Unavailable:
        def execute(self, statement):
            raise OperationalError('SELECT 1', {}, Exception('private database detail'))

    app.dependency_overrides[get_db] = lambda: Unavailable()
    response = client.get('/api/v1/health')
    assert response.status_code == 503
    assert 'private database detail' not in response.text
