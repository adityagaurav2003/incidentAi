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
os.environ['OPENAI_API_KEY'] = 'synthetic-test-key'
os.environ['LANGSMITH_TRACING'] = 'false'
os.environ['WEB_SEARCH_ENABLED'] = 'false'
os.environ['OPENAI_API_KEY'] = 'synthetic-test-key'
os.environ['LANGSMITH_API_KEY'] = ''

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
def account(db):
    # Compatibility helper for service tests: every API visitor uses this owner.
    from app.core.workspace import workspace_user
    def create(email=None):
        user = workspace_user(db)
        return {'id': str(user.id)}, {}
    return create

@pytest.fixture
def worker(db, monkeypatch):
    from app.services import investigations
    real_run = investigations.run
    @contextmanager
    def factory():
        yield db
    monkeypatch.setattr(investigations, 'run', lambda investigation_id: real_run(investigation_id, factory))


@pytest.fixture(autouse=True)
def mocked_live_providers(monkeypatch):
    """Offline provider doubles; production has no synthetic response path."""
    import hashlib
    import re
    from unittest.mock import MagicMock
    from app.ai import workflow
    from app.services import knowledge
    from report_factory import sample_report

    def vector(text):
        result = [0.0] * 1536
        for term in set(re.findall(r'[a-z0-9]+', text.lower())):
            result[int(hashlib.sha256(term.encode()).hexdigest(), 16) % 1536] += 1.0
        return result

    model = MagicMock()
    model.embed_documents.side_effect = lambda texts: [vector(text) for text in texts]
    model.embed_query.side_effect = vector
    monkeypatch.setattr(knowledge, 'embeddings', lambda: model)
    monkeypatch.setattr(workflow, 'generate', lambda state: sample_report())