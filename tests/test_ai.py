from report_factory import sample_report
from pathlib import Path
from uuid import UUID, uuid4
from unittest.mock import MagicMock

import pytest
from sqlalchemy import func, select

from app.ai import reporting
from app.ai.parsing import analyze
from app.ai.workflow import build_graph
from app.core.config import get_settings
from app.models import DocumentChunk, Incident, Investigation, KnowledgeDocument
from app.schemas.investigation import InternalEvidence, Observation
from app.services.knowledge import chunks, ingest, ingest_file, retrieve


def test_chunking_normalization():
    assert chunks('  hello\r\nworld  ') == ['hello\nworld']
    assert chunks('abcdefghij', size=6, overlap=2) == ['abcdef', 'efghij', 'ij']
    with pytest.raises(ValueError):
        chunks('abc', size=2, overlap=2)


def test_evaluation_source_paths_are_portable():
    from evaluation.run_eval import source_name
    assert source_name('sample_docs/sql_deadlocks.md') == 'sql_deadlocks.md'
    assert source_name('sample_docs\\sql_deadlocks.md') == 'sql_deadlocks.md'


def test_ingest_dedupe_and_retrieve(db, account):
    user, _ = account()
    doc = ingest_file(db, Path('sample_docs/sql_deadlocks.md'))
    same = ingest_file(db, Path('sample_docs/sql_deadlocks.md'))
    assert doc.id == same.id
    assert db.scalar(select(func.count()).select_from(KnowledgeDocument)) == 1
    results = retrieve(db, 'SQL deadlock 40P01', UUID(user['id']))
    assert results and results[0]['document_id'] == str(doc.id)
    assert retrieve(db, 'xyznotaword', UUID(user['id']))[0]['score'] == 0


def test_private_approved_history(db, account):
    user, _ = account()
    other, _ = account('other@example.com')
    owner_id = UUID(user['id'])
    incident = Incident(owner_id=owner_id, title='Timeout', description='', service='api', severity='low', logs='timeout')
    db.add(incident)
    db.flush()
    investigation = Investigation(incident_id=incident.id, status='running', report={'mode': 'live'})
    db.add(investigation)
    db.flush()
    source = f'incident:{incident.id}:investigation:{investigation.id}'
    ingest(db, 'Shared history', source, 'postgresql connection timeout solution', owner_id, incident.id)
    db.flush()
    assert not retrieve(db, 'postgresql', owner_id)
    investigation.status = 'awaiting_review'
    db.flush()
    assert retrieve(db, 'postgresql', owner_id)
    assert not retrieve(db, 'postgresql', uuid4())
    assert not retrieve(db, 'postgresql', owner_id, runbooks_only=True)
    investigation.status = 'rejected'
    db.flush()
    assert not retrieve(db, 'postgresql', owner_id)


@pytest.mark.parametrize('enough,expected_calls', [(True, 1), (False, 2)])
def test_graph_bounded_routing(enough, expected_calls):
    retrieval = MagicMock(return_value=[{'score': 0.9, 'chunk_id': str(uuid4()), 'document_id': str(uuid4()), 'title': 'runbook', 'excerpt': 'timeout'}] if enough else [])
    save = MagicMock()
    state = build_graph(retrieval, save).invoke({'logs': 'ERROR connection timed out'}, config={'recursion_limit': 16})
    assert retrieval.call_count == expected_calls
    assert state['insufficient'] is (not enough)
    assert state['report']['mode'] == 'live'
    save.assert_called_once()


def test_citation_verification():
    chunk_id, document_id = uuid4(), uuid4()
    report = sample_report()
    report.internal_evidence = [InternalEvidence(title='Fake title', document_id=document_id, chunk_id=chunk_id, excerpt='deadlock detected'), InternalEvidence(title='Fabricated', document_id=uuid4(), chunk_id=uuid4(), excerpt='invented')]
    report.observations = [Observation(text='A definitive root cause!', log_excerpt='ERROR', chunk_ids=[chunk_id]), Observation(text='Unsupported claim')]
    state = {'logs': 'ERROR deadlock', 'internal': [{'title': 'Real title', 'document_id': str(document_id), 'chunk_id': str(chunk_id), 'excerpt': 'ERROR deadlock detected'}]}
    verified = reporting.verify(report, state)
    assert len(verified.internal_evidence) == 1
    assert verified.internal_evidence[0].title == 'Real title'
    assert len(verified.observations) == 1
    assert verified.observations[0].text == 'Observed log text: ERROR'
    assert verified.confidence == 'low'


def test_malformed_model_bounded_retry(monkeypatch):
    monkeypatch.setattr(get_settings(), 'openai_api_key', __import__('pydantic').SecretStr('synthetic-key'))
    model = MagicMock()
    model.with_structured_output.return_value.invoke.return_value = {'parsed': None, 'parsing_error': 'bad'}
    monkeypatch.setattr(reporting, 'ChatOpenAI', MagicMock(return_value=model))
    with pytest.raises(ValueError, match='two attempts'):
        reporting.generate({'logs': 'synthetic ERROR'})
    assert model.with_structured_output.return_value.invoke.call_count == 2


def test_live_vector_retrieval_with_mocked_embeddings(db, account, monkeypatch):
    from app.services import knowledge
    user, _ = account()
    model = MagicMock()
    model.embed_documents.side_effect = lambda texts: [[1.0] + [0.0] * 1535 for _ in texts]
    model.embed_query.return_value = [1.0] + [0.0] * 1535
    monkeypatch.setattr(knowledge, 'embeddings', lambda: model)
    doc = ingest(db, 'Vector runbook', 'sample', 'connection timeout')
    ingest(db, 'Vector runbook', 'sample', 'connection timeout')
    assert model.embed_documents.call_count == 1
    results = retrieve(db, 'connection timeout', UUID(user['id']))
    assert results[0]['document_id'] == str(doc.id)
    assert results[0]['score'] == pytest.approx(1)


def test_disabled_tracing():
    from app.ai.tracing import investigation_tracing
    with investigation_tracing('synthetic-investigation'):
        assert analyze('ERROR SQLSTATE 40P01 deadlock')['technical_terms'] == ['SQL deadlock']


def test_trace_payload_redaction_and_unavailable_client(monkeypatch):
    from app.ai import tracing
    from pydantic import SecretStr
    safe = tracing.sanitize_run_ops([{'id': '123', 'name': 'analyze_logs', 'inputs': {'logs': 'secret'}, 'outputs': {'logs': 'secret'}, 'error': 'secret', 'serialized': {'secret': 'secret'}, 'extra': {'metadata': {'investigation_id': '123', 'logs': 'secret'}}}])
    assert 'secret' not in str(safe)
    monkeypatch.setattr(get_settings(), 'langsmith_tracing', True)
    monkeypatch.setattr(get_settings(), 'langsmith_api_key', SecretStr('synthetic'))
    monkeypatch.setattr(tracing, 'Client', MagicMock(side_effect=RuntimeError('offline')))
    with tracing.investigation_tracing('123'):
        assert True
