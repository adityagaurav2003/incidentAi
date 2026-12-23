from pathlib import Path
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from report_factory import sample_report
from sqlalchemy import func, select

from app.ai import reporting
from app.ai.parsing import analyze
from app.ai.workflow import build_graph
from app.config import get_settings
from app.models import Incident, Investigation, KnowledgeDocument
from app.schemas import InternalEvidence, Observation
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


def test_ingest_dedupe_and_retrieve(db):
    doc = ingest_file(db, Path('sample_docs/sql_deadlocks.md'))
    same = ingest_file(db, Path('sample_docs/sql_deadlocks.md'))
    assert doc.id == same.id
    assert db.scalar(select(func.count()).select_from(KnowledgeDocument)) == 1
    results = retrieve(db, 'SQL deadlock 40P01')
    assert results and results[0]['document_id'] == str(doc.id)
    assert retrieve(db, 'xyznotaword')[0]['score'] == 0


def test_history_visible_only_while_usable(db):
    incident = Incident(title='Timeout', description='', service='api', severity='low', logs='timeout')
    db.add(incident)
    db.flush()
    investigation = Investigation(incident_id=incident.id, status='running', report={'mode': 'live'})
    db.add(investigation)
    db.flush()
    source = f'incident:{incident.id}:investigation:{investigation.id}'
    ingest(db, 'Shared history', source, 'postgresql connection timeout solution', incident.id)
    db.flush()
    assert not retrieve(db, 'postgresql')
    investigation.status = 'awaiting_review'
    db.flush()
    assert retrieve(db, 'postgresql')
    assert not retrieve(db, 'postgresql', runbooks_only=True)
    investigation.status = 'rejected'
    db.flush()
    assert not retrieve(db, 'postgresql')


@pytest.mark.parametrize('enough,expected_calls', [(True, 1), (False, 2)])
def test_graph_bounded_routing(enough, expected_calls):
    retrieval = MagicMock(
        return_value=[
            {
                'score': 0.9,
                'chunk_id': str(uuid4()),
                'document_id': str(uuid4()),
                'title': 'runbook',
                'excerpt': 'timeout',
            }
        ]
        if enough
        else []
    )
    save = MagicMock()
    state = build_graph(retrieval, save).invoke({'logs': 'ERROR connection timed out'}, config={'recursion_limit': 16})
    assert retrieval.call_count == expected_calls
    assert state['insufficient'] is (not enough)
    assert state['report']['mode'] == 'live'
    save.assert_called_once()


def test_citation_verification():
    chunk_id, document_id = uuid4(), uuid4()
    report = sample_report()
    report.internal_evidence = [
        InternalEvidence(title='Fake title', document_id=document_id, chunk_id=chunk_id, excerpt='deadlock detected'),
        InternalEvidence(title='Fabricated', document_id=uuid4(), chunk_id=uuid4(), excerpt='invented'),
    ]
    report.observations = [
        Observation(text='A definitive root cause!', log_excerpt='ERROR', chunk_ids=[chunk_id]),
        Observation(text='Unsupported claim'),
    ]
    state = {
        'logs': 'ERROR deadlock',
        'internal': [
            {
                'title': 'Real title',
                'document_id': str(document_id),
                'chunk_id': str(chunk_id),
                'excerpt': 'ERROR deadlock detected',
            }
        ],
    }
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


def test_live_vector_retrieval_with_mocked_embeddings(db, monkeypatch):
    from app.services import knowledge

    model = MagicMock()
    model.embed_documents.side_effect = lambda texts: [[1.0] + [0.0] * 1535 for _ in texts]
    model.embed_query.return_value = [1.0] + [0.0] * 1535
    monkeypatch.setattr(knowledge, 'embeddings', lambda: model)
    doc = ingest(db, 'Vector runbook', 'sample', 'connection timeout')
    ingest(db, 'Vector runbook', 'sample', 'connection timeout')
    assert model.embed_documents.call_count == 1
    results = retrieve(db, 'connection timeout')
    assert results[0]['document_id'] == str(doc.id)
    assert results[0]['score'] == pytest.approx(1)


def test_disabled_tracing():
    from app.ai.tracing import investigation_tracing

    with investigation_tracing('synthetic-investigation'):
        assert analyze('ERROR SQLSTATE 40P01 deadlock')['technical_terms'] == ['SQL deadlock']


def test_trace_payload_redaction_and_unavailable_client(monkeypatch):
    from pydantic import SecretStr

    from app.ai import tracing

    safe = tracing.sanitize_run_ops(
        [
            {
                'id': '123',
                'name': 'analyze_logs',
                'inputs': {'logs': 'secret'},
                'outputs': {'logs': 'secret'},
                'error': 'secret',
                'serialized': {'secret': 'secret'},
                'extra': {'metadata': {'investigation_id': '123', 'logs': 'secret'}},
            }
        ]
    )
    assert 'secret' not in str(safe)
    monkeypatch.setattr(get_settings(), 'langsmith_tracing', True)
    monkeypatch.setattr(get_settings(), 'langsmith_api_key', SecretStr('synthetic'))
    monkeypatch.setattr(tracing, 'Client', MagicMock(side_effect=RuntimeError('offline')))
    with tracing.investigation_tracing('123'):
        assert True


def test_analysis_extracts_generic_errors_and_lines():
    logs = (
        '2026-12-01T10:00:00Z ERROR worker: ssl.SSLCertVerificationError: certificate verify failed\n'
        '2026-12-01T10:00:01Z ERROR worker: ssl.SSLCertVerificationError: certificate verify failed\n'
        'INFO request id=3f2a9c1e-0000-4000-8000-000000000001 ok\n'
        'WARN connect ECONNRESET 10.0.0.5:443, HTTP 503 from upstream'
    )
    analysis = analyze(logs)
    assert 'SSLCertVerificationError' in analysis['errors']
    assert 'ECONNRESET' in analysis['errors'] and 'HTTP 503' in analysis['errors']
    assert 'ERROR' not in analysis['errors']
    assert analysis['error_lines'][0] == 'ERROR worker: ssl.SSLCertVerificationError: certificate verify failed'
    assert not any('10.0.0.5' in line for line in analysis['error_lines'])
    # Generic "unauthorized" is no longer mislabelled as a JWT problem.
    assert analyze('HTTP 401 Unauthorized from S3')['technical_terms'] == []


def test_retry_uses_a_different_query_and_keeps_best_results():
    first = {'score': 0.1, 'chunk_id': 'a', 'document_id': 'd', 'title': 't', 'excerpt': 'x'}
    second = {'score': 0.6, 'chunk_id': 'b', 'document_id': 'd', 'title': 't', 'excerpt': 'y'}
    rescored = {**first, 'score': 0.7}
    retrieval = MagicMock(side_effect=[[first], [second, rescored]])
    state = build_graph(retrieval, MagicMock()).invoke(
        {'logs': 'ERROR FooBarError: thing broke'}, config={'recursion_limit': 16}
    )
    queries = [call.args[0] for call in retrieval.call_args_list]
    assert len(queries) == 2 and queries[0] != queries[1]
    # The retry keeps each chunk's best score; weak results never reach the model.
    assert [(item['chunk_id'], item['score']) for item in state['internal']] == [('a', 0.7), ('b', 0.6)]


@pytest.mark.parametrize(
    'excerpt,expected',
    [
        ('ERROR  connection   timed out', 'ERROR connection timed out'),
        ('error connection timed out', 'ERROR connection timed out'),
        ('"ERROR connection timed out."', 'ERROR connection timed out'),
        (
            'ERROR connection timed out after 30 seconds ... retrying pool checkout',
            'ERROR connection timed out after 30 seconds',
        ),
        ('ERROR conection timed out after 30 seconds', 'ERROR connection timed out after 30 seconds'),
        ('database is perfectly healthy', None),
        ('', None),
    ],
)
def test_locate_tolerates_formatting_but_not_invention(excerpt, expected):
    source = 'INFO start\nERROR connection timed out after 30 seconds; retrying pool checkout\nINFO done'
    span = reporting.locate(excerpt, source)
    if expected is None:
        assert span is None
    else:
        assert span is not None and all(line in source for line in span.split('\n'))
        assert span.lower().startswith(expected.lower()[:20])


def test_verification_keeps_confidence_when_most_claims_hold():
    chunk_id, document_id = uuid4(), uuid4()
    report = sample_report()
    report.confidence = 'high'
    report.internal_evidence = [
        InternalEvidence(title='t', document_id=document_id, chunk_id=chunk_id, excerpt='check  the pool size'),
        InternalEvidence(title='f', document_id=uuid4(), chunk_id=uuid4(), excerpt='invented'),
    ]
    report.observations = [
        Observation(text='timeout', log_excerpt='error connection timed out', chunk_ids=[chunk_id]),
        Observation(text='deadlock', log_excerpt='SQL deadlock', chunk_ids=[chunk_id]),
    ]
    state = {
        'logs': 'ERROR connection timed out\nERROR SQL deadlock 40P01',
        'internal': [
            {
                'title': 'Pool',
                'document_id': str(document_id),
                'chunk_id': str(chunk_id),
                'excerpt': 'Check the pool size first.',
            }
        ],
    }
    verified = reporting.verify(report, state)
    assert [o.log_excerpt for o in verified.observations] == ['ERROR connection timed out', 'SQL deadlock']
    assert verified.internal_evidence[0].excerpt == 'Check the pool size'
    assert verified.confidence == 'medium'


def test_locate_accepts_quotes_joining_non_adjacent_passages():
    # Real model output: three Redis errors quoted together, with other log lines between them.
    logs = (
        'T1 ERROR redis ConnectionError: Error 111 connecting to cache:6379. Connection refused.\n'
        'T2 WARN session cache unavailable, falling back to database\n'
        'T3 ERROR redis ConnectionError: Error 111 connecting to cache:6379. Connection refused.'
    )
    quote = 'T1 ERROR redis ConnectionError: Error 111 connecting to cache:6379. Connection refused.\nT3 ERROR redis ConnectionError'
    assert reporting.locate(quote, logs) is not None
    runbook = '## Symptoms\nRedis failures degrade latency.\n\n## Example logs\nx\n\n## Possible causes\nWrong endpoint or stopped server.'
    assert reporting.locate(
        'Redis failures degrade latency.\n\nPossible causes\nWrong endpoint or stopped server.', runbook
    )
    # Every part must be real: one invented line rejects the whole quote.
    assert reporting.locate('Redis failures degrade latency.\nRedis was deleted by an intern.', runbook) is None


@pytest.mark.parametrize(
    'missing,expected',
    [
        (['Transaction source code to confirm inconsistent lock ordering.'], 'medium'),
        (['Heap profiling data to verify a memory leak.'], 'medium'),
        (['Dashboard link for the on-call team.'], 'high'),
        ([], 'high'),
    ],
)
def test_high_confidence_capped_when_report_needs_confirmation(missing, expected):
    report = sample_report()
    report.confidence = 'high'
    report.confidence_explanation = 'Logs show a deadlock.'
    report.observations = [Observation(text='deadlock', log_excerpt='ERROR deadlock detected')]
    report.missing_information = missing
    verified = reporting.verify(report, {'logs': 'ERROR deadlock detected', 'internal': []})
    assert verified.confidence == expected
    if expected == 'medium':
        assert 'Capped at medium' in verified.confidence_explanation


def test_observation_linked_to_unverified_chunk_is_not_a_failed_claim():
    report = sample_report()
    report.confidence = 'medium'
    report.confidence_explanation = 'Logs are clear.'
    report.internal_evidence = []
    report.observations = [Observation(text='o', log_excerpt=f'ERROR line {i}', chunk_ids=[uuid4()]) for i in range(5)]
    logs = '\n'.join(f'ERROR line {i}' for i in range(5))
    verified = reporting.verify(report, {'logs': logs, 'internal': []})
    assert len(verified.observations) == 5 and all(not o.chunk_ids for o in verified.observations)
    assert verified.confidence == 'medium'


def test_focus_keeps_relevant_sentences_of_long_excerpts():
    from types import SimpleNamespace

    from app.ai.reporting import focus, locate

    runbook = (Path(__file__).parents[1] / 'sample_docs' / 'jwt_authentication_errors.md').read_text(encoding='utf-8')
    report = SimpleNamespace(
        hypotheses=['Clock skew on node gw-3 makes JWT validation fail with ImmatureSignatureError.'],
        detected_errors=['ImmatureSignatureError'],
    )
    excerpt = focus(runbook, report)
    assert 'clock skew' in excerpt
    assert 'Educational synthetic runbook' not in excerpt and '```' not in excerpt
    assert locate(excerpt, runbook) is not None
    assert focus('short quote', report) == 'short quote'


def test_log_lines_pasted_into_a_runbook_quote_are_dropped_not_counted():
    from app.ai.reporting import cite

    runbook = '## Possible causes\nExpired tokens, clock skew, wrong issuer/audience.'
    logs = 'WARN node=gw-3 jwt.exceptions.ImmatureSignatureError: The token is not yet valid (iat)'
    mixed = 'jwt.exceptions.ImmatureSignatureError: The token is not yet valid (iat)\nExpired tokens, clock skew, wrong issuer/audience.'
    assert cite(mixed, runbook, logs) == ('Expired tokens, clock skew, wrong issuer/audience', False)
    assert cite('jwt.exceptions.ImmatureSignatureError: The token is not yet valid (iat)', runbook, logs) == (
        None,
        False,
    )
    assert cite('Restart the database to fix clock skew.', runbook, logs) == (None, True)
