"""Tavily search: fixed official domains and allowlisted technical query terms only."""
import logging
from time import perf_counter
from urllib.parse import urlsplit, urlunsplit

import httpx
from langsmith import traceable

from app.ai.parsing import PATTERNS
from app.core.config import get_settings
from app.ai.tracing import trace_metadata

logger = logging.getLogger(__name__)
OFFICIAL_DOMAINS = ['postgresql.org', 'fastapi.tiangolo.com', 'docs.sqlalchemy.org', 'nodejs.org', 'docs.docker.com', 'redis.io', 'rabbitmq.com', 'developer.mozilla.org', 'pyjwt.readthedocs.io']


def safe_queries(analysis: dict) -> list[str]:
    # Nothing from raw logs, hostnames, URLs, tokens, or arbitrary model output is copied.
    # Unknown technical terms are discarded rather than attempting fallible redaction.
    terms = [term for term in analysis.get('technical_terms', []) if term in PATTERNS]
    return [f'{term} troubleshooting official documentation' for term in dict.fromkeys(terms)][:2]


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
    s = get_settings()
    if s.demo_mode or not s.web_search_enabled or not s.tavily_api_key.get_secret_value():
        return []
    results = {}
    started = perf_counter()
    requests = 0
    with httpx.Client(timeout=httpx.Timeout(4.0), follow_redirects=False) as client:
        for query in safe_queries(analysis):
            requests += 1
            try:
                response = client.post('https://api.tavily.com/search', headers={'Authorization': f'Bearer {s.tavily_api_key.get_secret_value()}'}, json={'query': query, 'max_results': 3, 'search_depth': 'basic', 'include_domains': OFFICIAL_DOMAINS, 'include_answer': False, 'include_raw_content': False})
                response.raise_for_status()
                for item in response.json().get('results', [])[:3]:
                    url = official_url(str(item.get('url', '')))
                    if url:
                        results[url] = {'title': str(item.get('title', 'Official documentation'))[:200], 'url': url, 'excerpt': str(item.get('content', ''))[:2000]}
            except (httpx.HTTPError, ValueError, TypeError, AttributeError):
                logger.warning('External documentation search unavailable')
    trace_metadata(search_requests=requests, search_results=len(results), search_latency_ms=round((perf_counter() - started) * 1000))
    return list(results.values())[:6]
