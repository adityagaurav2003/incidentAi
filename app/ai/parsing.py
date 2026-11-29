import re

PATTERNS = {
    'postgresql connection timeout': r'(?i)(connection.*timed?\s*out|connection.*timeout|psycopg.*operationalerror)',
    'JWT authentication error': r'(?i)(jwt|invalid.?token|expired.?token|unauthorized)',
    'API gateway timeout': r'(?i)(gateway.?timeout|\b504\b|upstream.*timed?\s*out)',
    'Node.js memory OOM': r'(?i)(heap out of memory|oomkilled|allocation failed)',
    'high CPU event loop blocking': r'(?i)(event.?loop.*(block|lag)|high cpu)',
    'Redis connection failure': r'(?i)(redis.*(refused|error|fail)|ECONNREFUSED.*6379)',
    'RabbitMQ consumer failure': r'(?i)(rabbitmq|PRECONDITION_FAILED|consumer.*cancel)',
    'SQL deadlock': r'(?i)(deadlock|40P01)',
    'Docker container crash': r'(?i)(crashloop|container.*exit|exec format error)',
    'HTTP 429 rate limit': r'(?i)(\b429\b|rate.?limit|too many requests)',
}


def analyze(logs: str) -> dict:
    return {
        'technical_terms': [name for name, pattern in PATTERNS.items() if re.search(pattern, logs)],
        'errors': list(dict.fromkeys(re.findall(r'\b(?:[A-Z][A-Za-z]*(?:Error|Exception)|E[A-Z_]{3,}|[45]\d{2}|40P01)\b', logs)))[:30],
        'timestamps': re.findall(r'\d{4}-\d\d-\d\d[T ][\d:.]+Z?', logs)[:10],
        'affected_services': list(dict.fromkeys(re.findall(r'(?i)\b(?:service|app|component)[=:]\s*([\w.-]+)', logs)))[:20],
        'repeated_failures': sum(bool(re.search(r'(?i)error|fail|timeout|exception', line)) for line in logs.splitlines()),
    }
