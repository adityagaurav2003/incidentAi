from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db import get_db
from app.main import create_app
from app.models import KnowledgeDocument


@pytest.fixture
def shared_client(db, monkeypatch):
    application = create_app()
    application.dependency_overrides[get_db] = lambda: db
    with TestClient(application) as client:
        yield client


def test_workspace_has_no_auth_endpoints_or_swagger_requirement(shared_client):
    assert shared_client.get('/').status_code == 200
    assert 'auth-form' not in shared_client.get('/').text
    assert 'Sign in' not in shared_client.get('/').text
    schema = shared_client.get('/openapi.json').json()
    assert not any('/auth/' in path for path in schema['paths'])
    assert 'securitySchemes' not in schema.get('components', {})
    assert all('security' not in operation for path in schema['paths'].values() for operation in path.values())
    assert shared_client.post('/api/v1/auth/register', json={}).status_code == 404
    assert shared_client.post('/api/v1/auth/login', json={}).status_code == 404
    assert 'auth_enabled' not in shared_client.get('/api/v1/config').json()


def test_records_need_no_credentials(shared_client):
    response = shared_client.post(
        '/api/v1/incidents', json={'title': 'Interview', 'service': 'api', 'logs': 'ERROR timeout'}
    )
    assert response.status_code == 201
    incident = response.json()
    assert 'owner_id' not in incident
    # An independent request needs no credentials and sees the same persisted record.
    assert shared_client.get('/api/v1/incidents').json()['items'][0]['id'] == incident['id']
    assert shared_client.get('/api/v1/incidents/' + incident['id']).status_code == 200


def test_shared_workflow_review_and_history(shared_client, db, worker):
    incident = shared_client.post(
        '/api/v1/incidents', json={'title': 'Timeout', 'service': 'api', 'logs': 'ERROR connection timed out'}
    ).json()
    started = shared_client.post(f'/api/v1/incidents/{incident["id"]}/investigations', json={})
    assert started.status_code == 202
    investigation_id = started.json()['id']
    url = '/api/v1/investigations/' + investigation_id
    assert shared_client.get(url).json()['status'] == 'awaiting_review'
    from app.services.knowledge import retrieve

    assert retrieve(db, 'connection timeout')
    assert (
        shared_client.post(url + '/review', json={'decision': 'request_revision', 'notes': 'Check metrics'}).status_code
        == 200
    )
    assert shared_client.get(url).json()['revision_count'] == 1
    assert shared_client.post(url + '/review', json={'decision': 'approve'}).json()['status'] == 'approved'
    assert db.scalar(select(KnowledgeDocument.incident_id)) == UUID(incident['id'])
    assert shared_client.get(f'/api/v1/incidents/{incident["id"]}/investigations').json()[0]['status'] == 'approved'


def test_ocr_no_longer_requires_auth(shared_client, monkeypatch):
    import io

    from PIL import Image

    from app.services import ocr

    image = io.BytesIO()
    Image.new('RGB', (100, 100), 'white').save(image, format='PNG')
    monkeypatch.setattr(ocr.pytesseract, 'image_to_string', lambda *a, **kw: 'ERROR timeout')
    response = shared_client.post('/api/v1/ocr/extract', files={'file': ('logs.png', image.getvalue(), 'image/png')})
    assert response.status_code == 200 and response.json()['text'] == 'ERROR timeout'


def test_config_has_no_daily_limit(shared_client):
    assert 'daily_limit' not in shared_client.get('/api/v1/config').json()
