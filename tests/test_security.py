from unittest.mock import MagicMock
from uuid import UUID

from pydantic import SecretStr
from report_factory import sample_report

from app.ai import reporting
from app.ai.workflow import build_graph
from app.config import get_settings
from app.models import Investigation
from app.services import investigations


def test_body_limit_including_without_content_length(client):
    response = client.post('/api/v1/incidents', content=b'x' * (6 * 1024 * 1024 + 1))
    assert response.status_code == 413


def test_security_headers(client):
    response = client.get('/')
    assert response.headers['x-content-type-options'] == 'nosniff'
    assert "script-src 'self'" in response.headers['content-security-policy']
    assert response.headers['x-frame-options'] == 'DENY'


def test_no_daily_investigation_quota(client, monkeypatch):
    monkeypatch.setattr(investigations, 'run', lambda investigation_id: None)

    def start():
        incident = client.post(
            '/api/v1/incidents', json={'title': 'Synthetic', 'service': 'api', 'logs': 'ERROR'}
        ).json()
        return client.post(f'/api/v1/incidents/{incident["id"]}/investigations', json={})

    for _ in range(7):
        assert start().status_code == 202


def test_live_model_success_with_mock(monkeypatch):
    monkeypatch.setattr(get_settings(), 'openai_api_key', SecretStr('synthetic-key'))
    model = MagicMock()
    model.with_structured_output.return_value.invoke.return_value = {
        'parsed': sample_report(),
        'parsing_error': None,
        'raw': MagicMock(usage_metadata={'input_tokens': 15, 'output_tokens': 10, 'total_tokens': 25}),
    }
    monkeypatch.setattr(reporting, 'ChatOpenAI', MagicMock(return_value=model))
    result = reporting.generate({'logs': 'ERROR synthetic'})
    assert result.mode == 'live'
    assert model.with_structured_output.return_value.invoke.call_count == 1


def test_live_pipeline_and_approved_history(client, db, worker, monkeypatch):
    from app.ai import workflow
    from app.services import knowledge

    monkeypatch.setattr(workflow, 'generate', reporting.generate)
    from sqlalchemy import select

    from app.models import DocumentChunk, KnowledgeDocument
    from app.schemas import InternalEvidence, Observation

    monkeypatch.setattr(get_settings(), 'openai_api_key', SecretStr('synthetic-key'))
    embeddings = MagicMock()
    embeddings.embed_documents.side_effect = lambda texts: [[1.0] + [0.0] * 1535 for text in texts]
    embeddings.embed_query.return_value = [1.0] + [0.0] * 1535
    monkeypatch.setattr(knowledge, 'embeddings', lambda: embeddings)
    document = knowledge.ingest(
        db, 'Timeout runbook', 'test-runbook', 'ERROR connection timed out. Check connection pool metrics.'
    )
    chunk = db.scalar(select(DocumentChunk).where(DocumentChunk.document_id == document.id))
    report = sample_report()
    report.observations = [
        Observation(text='Observed timeout', log_excerpt='ERROR connection timed out', chunk_ids=[chunk.id])
    ]
    report.internal_evidence = [
        InternalEvidence(
            title=document.title, document_id=document.id, chunk_id=chunk.id, excerpt='Check connection pool metrics.'
        )
    ]
    model = MagicMock()
    model.with_structured_output.return_value.invoke.return_value = {'parsed': report, 'parsing_error': None}
    monkeypatch.setattr(reporting, 'ChatOpenAI', MagicMock(return_value=model))
    incident = client.post(
        '/api/v1/incidents', json={'title': 'Timeout', 'service': 'api', 'logs': 'ERROR connection timed out'}
    ).json()
    started = client.post(f'/api/v1/incidents/{incident["id"]}/investigations', json={}).json()
    completed = client.get('/api/v1/investigations/' + started['id']).json()
    assert completed['status'] == 'awaiting_review'
    assert completed['report']['mode'] == 'live'
    assert len(completed['report']['internal_evidence']) == 1
    approved = client.post(f'/api/v1/investigations/{started["id"]}/review', json={'decision': 'approve'})
    assert approved.status_code == 200
    histories = db.scalars(select(KnowledgeDocument).where(KnowledgeDocument.incident_id.is_not(None))).all()
    assert histories and histories[0].incident_id == UUID(incident['id'])
    matches = knowledge.retrieve(db, 'connection timeout', k=5)
    assert str(histories[0].id) in {item['document_id'] for item in matches}


def test_demo_history_excluded_from_live_vector_search(db, monkeypatch):
    from app.models import Incident
    from app.services import knowledge

    incident = Incident(title='Sample', description='', service='api', severity='low', logs='ERROR')
    db.add(incident)
    db.flush()
    db.add(Investigation(incident_id=incident.id, status='approved'))
    embeddings = MagicMock()
    embeddings.embed_documents.return_value = [[1.0] + [0.0] * 1535]
    embeddings.embed_query.return_value = [1.0] + [0.0] * 1535
    monkeypatch.setattr(knowledge, 'embeddings', lambda: embeddings)
    knowledge.ingest(db, 'Demo history', 'demo-incident:synthetic', 'synthetic timeout', incident.id)
    assert knowledge.retrieve(db, 'timeout') == []


def test_enabled_langsmith_sdk_emits_redacted_graph_traces(monkeypatch):
    from langsmith import Client, tracing_context

    from app.ai.tracing import sanitize_run_ops

    emitted = []
    monkeypatch.setattr(Client, '_create_run', lambda self, run, **kw: emitted.append(run))
    monkeypatch.setattr(Client, '_update_run', lambda self, run, **kw: emitted.append(run))
    client = Client(
        api_key='synthetic-key',
        auto_batch_tracing=False,
        hide_inputs=True,
        hide_outputs=True,
        omit_traced_runtime_info=True,
        process_buffered_run_ops=sanitize_run_ops,
        run_ops_buffer_size=1,
    )
    with tracing_context(
        enabled=True, client=client, project_name='IncidentAI', metadata={'investigation_id': 'synthetic-id'}
    ):
        build_graph(lambda query: [], lambda report: None).invoke(
            {'logs': 'ERROR secret-never-upload-this'}, config={'run_name': 'IncidentAI investigation'}
        )
    client.flush(timeout=5)
    assert emitted
    assert {'analyze_logs', 'retrieve_internal_evidence', 'verify_evidence', 'save_report'} <= {
        run.get('name') for run in emitted
    }
    assert 'secret-never-upload-this' not in str(emitted)
    assert all(not run.get('inputs') and not run.get('outputs') for run in emitted)
    assert any(run.get('extra', {}).get('metadata', {}).get('investigation_id') == 'synthetic-id' for run in emitted)
    client.close(timeout=1)
