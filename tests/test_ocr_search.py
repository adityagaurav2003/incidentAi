import io
from unittest.mock import MagicMock

import httpx
import pytest
from fastapi import HTTPException
from PIL import Image
from pydantic import SecretStr
from report_factory import sample_report

from app.ai.parsing import analyze
from app.ai.reporting import verify
from app.ai.workflow import build_graph
from app.config import get_settings
from app.schemas import ExternalReference, Observation
from app.services import ocr, web_search


def image_bytes(format='PNG', size=(400, 100)):
    output = io.BytesIO()
    Image.new('RGB', size, 'white').save(output, format=format)
    return output.getvalue()


@pytest.mark.parametrize('format', ['PNG', 'JPEG', 'WEBP'])
def test_valid_ocr(client, monkeypatch, format):
    monkeypatch.setattr(ocr.pytesseract, 'image_to_string', lambda *a, **kw: 'ERROR synthetic timeout')
    response = client.post(
        '/api/v1/ocr/extract', files={'file': ('misleading.exe', image_bytes(format), 'application/octet-stream')}
    )
    assert response.status_code == 200
    assert response.json()['text'] == 'ERROR synthetic timeout'


@pytest.mark.parametrize(
    'data,status',
    [
        (b'not an image', 422),
        (b'x' * (ocr.MAX_BYTES + 1), 413),
        (image_bytes('GIF'), 415),
        (image_bytes(size=(6001, 1)), 413),
    ],
)
def test_invalid_ocr(data, status):
    with pytest.raises(HTTPException) as error:
        ocr.extract(data)
    assert error.value.status_code == status


def test_empty_and_unavailable_ocr(monkeypatch):
    monkeypatch.setattr(ocr.pytesseract, 'image_to_string', lambda *a, **kw: '')
    assert ocr.extract(image_bytes())['warning']

    def missing(*a, **kw):
        raise ocr.pytesseract.TesseractNotFoundError()

    monkeypatch.setattr(ocr.pytesseract, 'image_to_string', missing)
    with pytest.raises(HTTPException) as error:
        ocr.extract(image_bytes())
    assert error.value.status_code == 503


def test_safe_query_and_url():
    logs = 'JWT expired token secret-token password=secret api_key=sk-private https://internal.example 10.0.0.1 192.168.1.10'
    queries = web_search.safe_queries(analyze(logs))
    assert queries == ['JWT authentication error troubleshooting']
    for secret in ['secret-token', 'sk-private', 'internal.example', '10.0.0.1', '192.168', 'password']:
        assert secret not in ' '.join(queries)
    assert not web_search.safe_queries({'technical_terms': ['sk-secret secret.internal 10.0.0.1']})
    assert not web_search.safe_queries({'errors': ['sk-secret secret.internal', '10.0.0.1', 'https://x.test/a']})


def test_safe_queries_cover_errors_without_runbook():
    # The fallback must work for failures no runbook/pattern covers (the case it exists for).
    logs = '2026-12-01T10:00:00Z ERROR ssl.SSLCertVerificationError: certificate verify failed for host pay.internal.corp 10.1.2.3'
    analysis = analyze(logs)
    assert analysis['technical_terms'] == []
    queries = web_search.safe_queries(analysis)
    assert queries == ['SSLCertVerificationError error cause and fix']
    assert 'pay.internal' not in str(queries) and '10.1.2.3' not in str(queries)
    assert (
        web_search.official_url('https://www.postgresql.org/docs/current/?secret=abc')
        == 'https://www.postgresql.org/docs/current/'
    )
    assert web_search.official_url('https://discuss.elastic.co/t/123') is None
    assert web_search.official_url('https://www.mongodb.com/community/forums/t/sort-exceeded/298792') is None
    assert web_search.official_url('https://www.mongodb.com/docs/manual/reference/limits/')
    assert web_search.official_url('https://www.elastic.co/docs/x') == 'https://www.elastic.co/docs/x'
    for url in [
        'http://postgresql.org/docs',
        'https://postgresql.org.evil.test/',
        'https://user:pass@postgresql.org/',
        'https://127.0.0.1/',
        'javascript:alert(1)',
    ]:
        assert web_search.official_url(url) is None


def test_search_bounds_and_failures(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, 'web_search_enabled', True)
    monkeypatch.setattr(settings, 'openai_api_key', SecretStr('synthetic'))
    client = MagicMock()
    response = MagicMock()
    response.json.return_value = {
        'output': [
            {
                'type': 'message',
                'content': [
                    {
                        'type': 'output_text',
                        'text': 'Search summary',
                        'annotations': [
                            {'type': 'url_citation', 'title': 'Docs', 'url': f'https://postgresql.org/docs/{i}'}
                            for i in range(10)
                        ],
                    }
                ],
            }
        ]
    }
    client.post.return_value = response
    manager = MagicMock()
    manager.__enter__.return_value = client
    monkeypatch.setattr(web_search.httpx, 'Client', lambda **kw: manager)
    analysis = {'technical_terms': list(__import__('app.ai.parsing', fromlist=['PATTERNS']).PATTERNS)}
    assert len(web_search.search(analysis)) == 3
    assert client.post.call_count == 1
    assert client.post.call_args.kwargs['json']['max_tool_calls'] == 1
    client.post.side_effect = httpx.ConnectTimeout('unavailable')
    assert web_search.search(analysis) == []


@pytest.mark.parametrize(
    'consent,enabled,enough,expected',
    [(False, True, False, 0), (True, False, False, 0), (True, True, True, 0), (True, True, False, 1)],
)
def test_conditional_search(monkeypatch, consent, enabled, enough, expected):
    import app.ai.workflow as workflow

    monkeypatch.setattr(get_settings(), 'web_search_enabled', enabled)
    monkeypatch.setattr(workflow, 'generate', lambda state: sample_report())
    retrieval = MagicMock(return_value=[{'score': 0.9, 'chunk_id': 'test'}] if enough else [])
    search = MagicMock(return_value=[])
    graph = build_graph(retrieval, lambda report: None, search)
    graph.invoke({'logs': 'ERROR JWT expired', 'allow_external_search': consent})
    assert search.call_count == expected
    assert retrieval.call_count == (1 if enough else 2)


def test_external_references_must_match_retrieved_sources():
    report = sample_report()
    report.external_references = [
        ExternalReference(title='Fake title', url='https://postgresql.org/docs/', excerpt='connection limit'),
        ExternalReference(title='Fabricated', url='https://example.com', excerpt='invented'),
    ]
    state = {
        'logs': 'ERROR',
        'internal': [],
        'external': [
            {'title': 'PostgreSQL docs', 'url': 'https://postgresql.org/docs/', 'excerpt': 'Check the connection limit'}
        ],
    }
    result = verify(report, state)
    assert len(result.external_references) == 1
    assert result.external_references[0].title == 'PostgreSQL docs'
    assert result.internal_evidence == []


@pytest.mark.parametrize(
    'enabled,consent,results,note',
    [
        (False, True, [], 'turned off on the server'),
        (True, False, [], 'not allowed'),
        (True, True, [], 'returned no usable references'),
    ],
)
def test_report_explains_missing_external_references(monkeypatch, enabled, consent, results, note):
    import app.ai.workflow as workflow

    monkeypatch.setattr(get_settings(), 'web_search_enabled', enabled)
    monkeypatch.setattr(workflow, 'generate', lambda state: sample_report())
    graph = build_graph(MagicMock(return_value=[]), lambda report: None, MagicMock(return_value=results))
    report = graph.invoke({'logs': 'ERROR TLS failed', 'allow_external_search': consent})['report']
    assert any(note in item for item in report['missing_information'])
    assert report['confidence'] == 'low'
    assert 'rests on the logs alone' in report['confidence_explanation']
    assert 'were omitted' not in report['confidence_explanation']


def test_no_search_note_when_internal_evidence_is_sufficient(monkeypatch):
    import app.ai.workflow as workflow

    monkeypatch.setattr(workflow, 'generate', lambda state: sample_report())
    hit = [{'score': 0.9, 'chunk_id': 'c', 'document_id': 'd', 'title': 't', 'excerpt': 'x'}]
    report = build_graph(MagicMock(return_value=hit), lambda r: None, MagicMock()).invoke({'logs': 'ERROR'})['report']
    assert not any(item.startswith('Official documentation search') for item in report['missing_information'])


@pytest.mark.parametrize('score,searched', [(0.45, True), (0.7, False)])
def test_unrelated_history_does_not_block_documentation_search(monkeypatch, score, searched):
    import app.ai.workflow as workflow

    monkeypatch.setattr(get_settings(), 'web_search_enabled', True)
    monkeypatch.setattr(workflow, 'generate', lambda state: sample_report())
    history = [
        {
            'score': score,
            'chunk_id': 'h',
            'document_id': 'd',
            'title': 'Old incident',
            'excerpt': 'x',
            'kind': 'history',
        }
    ]
    search = MagicMock(return_value=[])
    state = build_graph(MagicMock(return_value=history), lambda r: None, search).invoke(
        {'logs': 'ERROR ClusterBlockException', 'allow_external_search': True}
    )
    assert search.called is searched
    assert bool(state['internal']) is not searched


@pytest.mark.parametrize(
    'logs,score,searched',
    [
        ('ERROR CommitFailedException: consumer was kicked out of the group', 0.47, True),
        ('ERROR CommitFailedException: consumer was kicked out of the group', 0.6, False),
        ('ERROR redis connection refused', 0.4, False),
    ],
)
def test_runbook_without_known_category_needs_strong_match(monkeypatch, logs, score, searched):
    import app.ai.workflow as workflow

    monkeypatch.setattr(get_settings(), 'web_search_enabled', True)
    monkeypatch.setattr(workflow, 'generate', lambda state: sample_report())
    runbook = [
        {'score': score, 'chunk_id': 'r', 'document_id': 'd', 'title': 'Runbook', 'excerpt': 'x', 'kind': 'runbook'}
    ]
    search = MagicMock(return_value=[])
    state = build_graph(MagicMock(return_value=runbook), lambda r: None, search).invoke(
        {'logs': logs, 'allow_external_search': True}
    )
    assert search.called is searched
    assert state['internal'] == ([] if searched else runbook)


def test_documentation_backed_report_is_not_forced_low(monkeypatch):
    import app.ai.workflow as workflow

    def generate(state):
        report = sample_report()
        report.confidence = 'high'
        report.observations = [Observation(text='o', log_excerpt='ERROR ClusterBlockException')]
        report.external_references = [
            ExternalReference(title='t', url='https://www.elastic.co/docs/x', excerpt='read-only block')
        ]
        return report

    monkeypatch.setattr(get_settings(), 'web_search_enabled', True)
    monkeypatch.setattr(workflow, 'generate', generate)
    docs = [
        {'title': 'Elastic docs', 'url': 'https://www.elastic.co/docs/x', 'excerpt': 'The index has a read-only block.'}
    ]
    graph = build_graph(MagicMock(return_value=[]), lambda r: None, MagicMock(return_value=docs))
    report = graph.invoke({'logs': 'ERROR ClusterBlockException', 'allow_external_search': True})['report']
    assert report['confidence'] == 'medium'
    assert 'official documentation' in report['confidence_explanation']


def test_cited_passage_is_the_paragraph_before_the_citation():
    text = (
        'Intro paragraph.\n\n'
        '- Disk pressure sets a read-only block. ([elastic.co](https://www.elastic.co/docs/a))\n\n'
        'Other paragraph.'
    )
    start = text.index('([elastic.co]')
    assert web_search.cited_passage(text, start) == 'Disk pressure sets a read-only block.'
    assert 'https://' not in web_search.cited_passage(text, None)


@pytest.mark.parametrize(
    'logs,query',
    [
        (
            "Error: EMFILE: too many open files, open '/data/u/IMG_1.jpg'\nError: EMFILE: too many open files, uv_pipe_open",
            'EMFILE Node.js error cause and fix',
        ),
        (
            'Traceback (most recent call last):\n  File "/srv/app/main.py", line 4, in <module>\nOSError: EMFILE',
            'OSError Python error cause and fix',
        ),
        ('ERROR EMFILE too many open files', 'EMFILE error cause and fix'),
    ],
)
def test_search_query_names_the_runtime_only(logs, query):
    queries = web_search.safe_queries(analyze(logs))
    assert queries[0] == query
    assert 'IMG_1' not in str(queries) and '/srv/app' not in str(queries)
    assert not web_search.safe_queries({'errors': ['EMFILE'], 'runtime': 'evil.internal 10.0.0.1'})[0].count('evil')


def test_named_error_codes_lead_the_search():
    logs = (
        'ERROR MongoServerError: Sort exceeded memory limit of 104857600 bytes '
        'code=292 codeName=QueryExceededMemoryLimitNoDiskUseAllowed tenant=t_118'
    )
    queries = web_search.safe_queries(analyze(logs))
    assert queries[0] == 'QueryExceededMemoryLimitNoDiskUseAllowed error cause and fix'
    assert 't_118' not in str(queries)
