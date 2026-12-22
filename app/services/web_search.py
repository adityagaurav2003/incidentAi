"""OpenAI web search restricted to official documentation and identifier-only queries."""

import logging
import re
from time import perf_counter
from urllib.parse import urlsplit, urlunsplit

import httpx
from langsmith import traceable

from app.ai.parsing import PATTERNS
from app.ai.tracing import trace_metadata
from app.config import get_settings

logger = logging.getLogger(__name__)
OFFICIAL_DOMAINS = [
    'postgresql.org',
    'fastapi.tiangolo.com',
    'docs.sqlalchemy.org',
    'nodejs.org',
    'docs.docker.com',
    'redis.io',
    'rabbitmq.com',
    'developer.mozilla.org',
    'pyjwt.readthedocs.io',
    'docs.python.org',
    'kubernetes.io',
    'nginx.org',
    'openssl.org',
    'mysql.com',
    'mongodb.com',
    'docs.aws.amazon.com',
    'learn.microsoft.com',
    'cloud.google.com',
    'docs.oracle.com',
    'go.dev',
    'docs.spring.io',
    'kafka.apache.org',
    'elastic.co',
    'grafana.com',
    'prometheus.io',
]
MAX_QUERIES = 3
# Accept only what parsing.ERROR_ID / HTTP_STATUS produce: identifier-shaped tokens.
SAFE_IDENTIFIER = re.compile(r'^(?:[A-Za-z][A-Za-z0-9_]{2,60}|HTTP [45]\d{2}|SQLSTATE\s?[0-9A-Z]{5})$')


def safe_queries(analysis: dict) -> list[str]:
    """Build queries from known categories plus generic error identifiers.

    Nothing from raw log lines, hostnames, URLs, paths, tokens or model output is
    sent; only identifier-shaped values such as `SSLCertVerificationError` or
    `ECONNRESET`. That lets the fallback help with failures no runbook covers.
    """
    terms = [term for term in analysis.get('technical_terms', []) if term in PATTERNS]
    queries = [f'{term} troubleshooting' for term in dict.fromkeys(terms)]
    identifiers = [value for value in dict.fromkeys(analysis.get('errors', [])) if SAFE_IDENTIFIER.match(value)]
    # Specific identifiers (exception classes, errno codes) beat bare HTTP statuses.
    identifiers.sort(key=lambda value: value.startswith('HTTP '))
    queries += [f'{value} error cause and fix' for value in identifiers]
    return queries[:MAX_QUERIES]


def official_url(value: str) -> str | None:
    try:
        parts = urlsplit(value)
        host = (parts.hostname or '').lower()
        if parts.scheme != 'https' or parts.username or parts.password or parts.port not in (None, 443):
            return None
        if not any(host == domain or host.endswith('.' + domain) for domain in OFFICIAL_DOMAINS):
            return None
        return urlunsplit(('https', host, parts.path, '', ''))
    except ValueError:
        return None


@traceable(name='official_documentation_search', run_type='tool')
def search(analysis: dict) -> list[dict]:
    """One bounded OpenAI search request; raw incident logs are never sent to search."""
    s = get_settings()
    queries = safe_queries(analysis)
    if not s.web_search_enabled or not s.openai_api_key.get_secret_value() or not queries:
        return []
    started = perf_counter()
    results = {}
    try:
        with httpx.Client(timeout=httpx.Timeout(s.llm_timeout_seconds), follow_redirects=False) as client:
            response = client.post(
                'https://api.openai.com/v1/responses',
                headers={'Authorization': f'Bearer {s.openai_api_key.get_secret_value()}'},
                json={
                    'model': s.chat_model,
                    'store': False,
                    'input': 'Search official documentation for: '
                    + '; '.join(queries)
                    + '. Give a brief troubleshooting summary with citations.',
                    'tools': [
                        {
                            'type': 'web_search',
                            'search_context_size': 'low',
                            'filters': {'allowed_domains': OFFICIAL_DOMAINS},
                        }
                    ],
                    'tool_choice': 'required',
                    'max_tool_calls': 1,
                    'max_output_tokens': 600,
                },
            )
            response.raise_for_status()
            for output in response.json().get('output', []):
                if output.get('type') != 'message':
                    continue
                for content in output.get('content', []):
                    if content.get('type') != 'output_text':
                        continue
                    for citation in content.get('annotations', []):
                        if citation.get('type') != 'url_citation':
                            continue
                        url = official_url(citation.get('url', ''))
                        if url:
                            results[url] = {
                                'title': str(citation.get('title', 'Official documentation'))[:200],
                                'url': url,
                                'excerpt': str(content.get('text', ''))[:2000],
                            }
    except (httpx.HTTPError, ValueError, TypeError, AttributeError):
        logger.warning('External documentation search unavailable')
    trace_metadata(
        search_requests=1, search_results=len(results), search_latency_ms=round((perf_counter() - started) * 1000)
    )
    return list(results.values())[:3]
