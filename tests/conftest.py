import os
from contextlib import contextmanager

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

TEST_URL = os.environ.get('TEST_DATABASE_URL', 'postgresql+psycopg://incidentai_test:isolated-test-password@127.0.0.1:55432/incidentai_test?connect_timeout=5')
# Fixtures use rollback, but migrations still require an explicitly isolated DB.
if not (make_url(TEST_URL).database or '').endswith('_test'):
    raise RuntimeError('TEST_DATABASE_URL must use a database name ending in _test')
os.environ['DATABASE_URL'] = TEST_URL
os.environ['AUTH_ENABLED'] = 'true'  # Keep optional secured-mode regression coverage.
os.environ['JWT_SECRET'] = 'synthetic-test-signing-key-at-least-32-characters'
os.environ['REGISTRATION_INVITE_CODE'] = 'synthetic-test-invite-code'
os.environ['DEMO_MODE'] = 'true'
os.environ['LANGSMITH_TRACING'] = 'false'
os.environ['WEB_SEARCH_ENABLED'] = 'false'
os.environ['OPENAI_API_KEY'] = ''
os.environ['TAVILY_API_KEY'] = ''
os.environ['LANGSMITH_API_KEY'] = ''
os.environ['MCP_ACCESS_TOKEN'] = ''

from app.core.config import get_settings
from app.db.session import get_db
from app.main import app


@pytest.fixture(scope='session')
def engine():
    get_settings.cache_clear()
    command.upgrade(Config('alembic.ini'), 'head')
    engine = create_engine(TEST_URL)
    yield engine
    engine.dispose()


@pytest.fixture
def db(engine):
    # API commits release savepoints; the enclosing transaction always rolls back.
    with engine.connect() as connection:
        transaction = connection.begin()
        with Session(bind=connection, join_transaction_mode='create_savepoint', expire_on_commit=False) as session:
            yield session
        transaction.rollback()


@pytest.fixture
def client(db):
    def override_db():
        yield db
    app.dependency_overrides[get_db] = override_db
    app.middleware_stack = None  # Isolate the in-memory auth limiter for each test.
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()


@pytest.fixture
def account(client):
    def create(email='dev@example.com'):
        data = {'email': email, 'password': 'a-long-test-password', 'invite_code': os.environ['REGISTRATION_INVITE_CODE']}
        response = client.post('/api/v1/auth/register', json=data)
        assert response.status_code == 201, response.text
        token = client.post('/api/v1/auth/login', json={'email': email, 'password': data['password']})
        assert token.status_code == 200, token.text
        return response.json(), {'Authorization': f"Bearer {token.json()['access_token']}"}
    return create


@pytest.fixture
def worker(db, monkeypatch):
    from app.services import investigations
    real_run = investigations.run
    @contextmanager
    def factory():
        yield db
    monkeypatch.setattr(investigations, 'run', lambda investigation_id: real_run(investigation_id, factory))
