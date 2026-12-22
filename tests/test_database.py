from uuid import uuid4

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError

from app.models import (
    DocumentChunk,
    Incident,
    Investigation,
    KnowledgeDocument,
    ReviewDecision,
)


@pytest.mark.parametrize('violation', ['severity', 'logs', 'revision', 'status', 'review', 'hash', 'chunk_fk'])
def test_database_constraints(db, violation):
    incident = Incident(title='Test', description='', service='api', severity='high', logs='ERROR')
    db.add(incident)
    db.flush()
    investigation = Investigation(incident_id=incident.id)
    db.add(investigation)
    db.flush()
    document = KnowledgeDocument(title='Runbook', source='sample', content_hash='a' * 64)
    db.add(document)
    db.flush()
    if violation == 'severity':
        incident.severity = 'invalid'
    elif violation == 'logs':
        incident.logs = ''
    elif violation == 'revision':
        investigation.revision_count = 3
    elif violation == 'status':
        investigation.status = 'invalid'
    elif violation == 'review':
        db.add(ReviewDecision(investigation_id=investigation.id, decision='invalid'))
    elif violation == 'hash':
        db.add(KnowledgeDocument(title='Duplicate', source='sample', content_hash=document.content_hash))
    else:
        db.add(DocumentChunk(document_id=uuid4(), content='missing document'))
    with pytest.raises(IntegrityError):
        db.flush()
    db.rollback()


def test_schema_jsonb_and_pgvector(db, engine):
    tables = inspect(engine).get_table_names()
    assert 'users' not in tables
    assert 'owner_id' not in {column['name'] for column in inspect(engine).get_columns('incidents')}
    assert 'owner_id' not in {column['name'] for column in inspect(engine).get_columns('knowledge_documents')}
    assert 'reviewer_id' not in {column['name'] for column in inspect(engine).get_columns('review_decisions')}
    assert {'incidents', 'investigations', 'review_decisions', 'knowledge_documents', 'document_chunks'} <= set(tables)
    assert db.scalar(text("SELECT extname FROM pg_extension WHERE extname='vector'")) == 'vector'
    document = KnowledgeDocument(title='Test', source='sample', content_hash='b' * 64)
    db.add(document)
    db.flush()
    chunk = DocumentChunk(
        document_id=document.id, content='timeout', embedding=[0.1] * 1536, chunk_metadata={'section': 'symptoms'}
    )
    db.add(chunk)
    db.flush()
    db.expire(chunk)
    assert len(chunk.embedding) == 1536
    assert chunk.chunk_metadata == {'section': 'symptoms'}
