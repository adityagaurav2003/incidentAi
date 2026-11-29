from contextlib import nullcontext
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import func, select

from app.core.config import Settings, get_settings
from app.core.security import WORKSPACE_USER_ID
from app.db.session import get_db
from app.main import create_app
from app.models import Incident, KnowledgeDocument, User


@pytest.fixture
def shared_client(db, monkeypatch):
    monkeypatch.setattr(get_settings(), 'auth_enabled', False)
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
    assert shared_client.get('/api/v1/config').json()['auth_enabled'] is False


def test_shared_owner_is_stable_without_tokens(shared_client, db):
    response = shared_client.post('/api/v1/incidents', json={'title': 'Interview', 'service': 'api', 'logs': 'ERROR timeout'})
    assert response.status_code == 201
    incident = response.json()
    assert incident['owner_id'] == str(WORKSPACE_USER_ID)
    # An independent request needs no credentials and sees the same persisted record.
    assert shared_client.get('/api/v1/incidents').json()['items'][0]['id'] == incident['id']
    assert shared_client.get('/api/v1/incidents/' + incident['id']).status_code == 200
    assert db.scalar(select(func.count()).select_from(User).where(User.id == WORKSPACE_USER_ID)) == 1


def test_shared_workflow_review_and_history(shared_client, db, worker):
    incident = shared_client.post('/api/v1/incidents', json={'title': 'Timeout', 'service': 'api', 'logs': 'ERROR connection timed out'}).json()
    started = shared_client.post(f"/api/v1/incidents/{incident['id']}/investigations", json={})
    assert started.status_code == 202
    investigation_id = started.json()['id']
    url = '/api/v1/investigations/' + investigation_id
    assert shared_client.get(url).json()['status'] == 'awaiting_review'
    assert shared_client.post(url + '/review', json={'decision': 'request_revision', 'notes': 'Check metrics'}).status_code == 200
    assert shared_client.get(url).json()['revision_count'] == 1
    assert shared_client.post(url + '/review', json={'decision': 'approve'}).json()['status'] == 'approved'
    assert db.scalar(select(KnowledgeDocument.owner_id)) == WORKSPACE_USER_ID
    assert shared_client.get(f"/api/v1/incidents/{incident['id']}/investigations").json()[0]['status'] == 'approved'


def test_existing_account_records_are_preserved_separately(shared_client, db):
    existing_user = User(email='existing@example.com', password_hash='unused', role='user')
    db.add(existing_user)
    db.flush()
    existing = Incident(owner_id=existing_user.id, title='Existing private record', description='', service='api', severity='low', logs='Old data')
    db.add(existing)
    db.commit()
    assert shared_client.get('/api/v1/incidents/' + str(existing.id)).status_code == 404
    assert shared_client.get('/api/v1/incidents').json()['total'] == 0
    assert db.get(Incident, existing.id).logs == 'Old data'


def test_ocr_no_longer_requires_auth(shared_client, monkeypatch):
    import io
    from PIL import Image
    from app.services import ocr
    image = io.BytesIO()
    Image.new('RGB', (100, 100), 'white').save(image, format='PNG')
    monkeypatch.setattr(ocr.pytesseract, 'image_to_string', lambda *a, **kw: 'ERROR timeout')
    response = shared_client.post('/api/v1/ocr/extract', files={'file': ('logs.png', image.getvalue(), 'image/png')})
    assert response.status_code == 200 and response.json()['text'] == 'ERROR timeout'


def test_mcp_uses_same_workspace_without_token(shared_client, db, monkeypatch):
    from app import mcp_server
    incident = shared_client.post('/api/v1/incidents', json={'title': 'MCP demo', 'service': 'api', 'logs': 'ERROR'}).json()
    monkeypatch.setattr(mcp_server, 'Session', lambda *a, **kw: nullcontext(db))
    monkeypatch.setattr(get_settings(), 'mcp_access_token', SecretStr(''))
    assert mcp_server.get_incident_details(UUID(incident['id']))['owner_id'] == str(WORKSPACE_USER_ID)


def test_repeatable_free_demo_and_bounded_live_usage(shared_client, monkeypatch):
    from app.services import investigations
    monkeypatch.setattr(investigations, 'run', lambda investigation_id: None)
    def start():
        incident = shared_client.post('/api/v1/incidents', json={'title': 'Demo', 'service': 'api', 'logs': 'ERROR'}).json()
        return shared_client.post(f"/api/v1/incidents/{incident['id']}/investigations", json={})
    for _ in range(7):
        assert start().status_code == 202
    assert shared_client.get('/api/v1/config').json()['daily_limit'] is None
    monkeypatch.setattr(get_settings(), 'demo_mode', False)
    assert start().status_code == 429


def test_interview_configuration_needs_no_auth_secrets():
    settings = Settings(_env_file=None, database_url='postgresql+psycopg://localhost/demo', auth_enabled=False, jwt_secret='', registration_invite_code='')
    assert settings.auth_enabled is False
