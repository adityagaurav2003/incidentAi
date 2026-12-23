"""Deterministic log analysis.

Known patterns label common incident categories, but analysis does not depend on
them: generic extraction of error identifiers and normalized error lines lets
retrieval and documentation search work for failures the patterns do not cover.
"""

import re

PATTERNS = {
    'postgresql connection timeout': r'(?i)((postgres|psycopg|pg_|sqlalchemy).*(timed?\s*out|timeout)|psycopg.*operationalerror|could not connect to server)',
    'JWT authentication error': r'(?i)(\bjwt\b|invalid.?token|expired.?token|token.{0,20}expired|signature (verification failed|has expired))',
    'API gateway timeout': r'(?i)(gateway.?timeout|\b504\b|upstream.*timed?\s*out)',
    'Node.js memory OOM': r'(?i)(heap out of memory|oomkilled|allocation failed)',
    'high CPU event loop blocking': r'(?i)(event.?loop.*(block|lag)|high cpu)',
    'Redis connection failure': r'(?i)(redis.*(refused|error|fail)|ECONNREFUSED.*6379)',
    'RabbitMQ consumer failure': r'(?i)(rabbitmq|amqp|PRECONDITION_FAILED|consumer.*cancel)',
    'SQL deadlock': r'(?i)(deadlock|40P01)',
    'Docker container crash': r'(?i)(crashloop|container.*exit|exec format error)',
    'HTTP 429 rate limit': r'(?i)(\b429\b|rate.?limit|too many requests)',
}

# Identifiers only: class names, errno-style codes, SQLSTATEs and HTTP statuses.
# These are generic technical tokens, never hostnames, paths, values or secrets.
ERROR_ID = re.compile(
    r'\b(?:[A-Z][A-Za-z0-9]*(?:Error|Exception|Fault|Timeout)'
    r'|E(?:CONN[A-Z]+|TIMEDOUT|NOTFOUND|ADDRINUSE|ADDRNOTAVAIL|PIPE|ACCES|NOENT|NOMEM|HOSTUNREACH|NETUNREACH|AI_AGAIN|MFILE|PERM)'
    r'|[A-Z]+(?:_[A-Z]+)*_(?:FAILED|ERROR|DENIED|INVALID|TIMEOUT|REFUSED|EXCEEDED|NOT_FOUND|UNAVAILABLE)'
    r'|SQLSTATE\s?[0-9A-Z]{5}|[0-9]{2}P[0-9]{2})\b'
)
# Named error codes (e.g. MongoDB codeName=QueryExceededMemoryLimitNoDiskUseAllowed) are more specific than the class.
CODE_NAME = re.compile(r'\b(?:codeName|error_code|errorCode|reason)[=:]\s*"?([A-Z][A-Za-z0-9_]{5,60})\b')
HTTP_STATUS = re.compile(r'(?i)(?:\bHTTP(?:/\d(?:\.\d)?)?\s+|\bstatus(?:[ _]?code)?[=: ]\s*)([45]\d{2})\b')
ERROR_LINE = re.compile(
    r'(?i)\b(error|fatal|critical|panic|exception|fail(ed|ure)?|timed?\s*out|refused|denied|unavailable|traceback)\b'
)

_NOISE = [
    (re.compile(r'\d{4}-\d\d-\d\d[T ][\d:.,]+(Z|[+-]\d\d:?\d\d)?'), ''),
    (re.compile(r'\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b', re.I), '<id>'),
    (re.compile(r'\b(?:\d{1,3}\.){3}\d{1,3}(?::\d+)?\b'), '<ip>'),
    (re.compile(r'\b0x[0-9a-f]+\b', re.I), '<hex>'),
    (re.compile(r'\b[0-9a-f]{16,}\b', re.I), '<hex>'),
    (re.compile(r'\s+'), ' '),
]


def normalize_line(line: str) -> str:
    for pattern, replacement in _NOISE:
        line = pattern.sub(replacement, line)
    return line.strip(' -|:[]')[:300]


def error_lines(logs: str, limit: int = 8) -> list[str]:
    """Distinct failure lines with timestamps, IDs and addresses stripped."""
    seen = {}
    for line in logs.splitlines():
        if ERROR_LINE.search(line):
            normalized = normalize_line(line)
            if normalized:
                seen[normalized] = seen.get(normalized, 0) + 1
    return sorted(seen, key=lambda item: -seen[item])[:limit]


# Fixed runtime names detected from log signatures; only the name (never log text) may reach search.
RUNTIMES = {
    'Node.js': r'\buv_[a-z_]+|\bnode:internal\b|\bnode_modules/|\(node:\d+\)',
    'Python': r'Traceback \(most recent call last\)|File "[^"]+\.py", line \d+|\b_ssl\.c\b',
    'Java': r'\bat (?:java|javax|org|com)\.[\w.$]+\(|\bjava\.lang\.|Exception in thread "',
    'Go': r'\bgoroutine \d+ \[|\.go:\d+\b',
    '.NET': r'\bSystem\.[A-Z]\w*Exception\b',
}


def detect_runtime(logs: str) -> str | None:
    return next((name for name, pattern in RUNTIMES.items() if re.search(pattern, logs)), None)


def analyze(logs: str) -> dict:
    errors = CODE_NAME.findall(logs) + [match.group(0) for match in ERROR_ID.finditer(logs)]
    errors += [f'HTTP {code}' for code in HTTP_STATUS.findall(logs)]
    services = re.findall(r'(?i)\b(?:service|app|component)[=:]\s*([\w.-]+)', logs)
    return {
        'technical_terms': [name for name, pattern in PATTERNS.items() if re.search(pattern, logs)],
        'errors': list(dict.fromkeys(errors))[:30],
        'error_lines': error_lines(logs),
        'timestamps': re.findall(r'\d{4}-\d\d-\d\d[T ][\d:.]+Z?', logs)[:10],
        'affected_services': list(dict.fromkeys(services))[:20],
        'repeated_failures': sum(bool(ERROR_LINE.search(line)) for line in logs.splitlines()),
        'runtime': detect_runtime(logs),
    }
