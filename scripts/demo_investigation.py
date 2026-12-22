"""Run one live investigation against a running app and save it as docs/example_report.json.

Uses paid OpenAI calls. Usage: BASE_URL=http://127.0.0.1:8010 python scripts/demo_investigation.py
"""

import json
import os
import sys
import time
from pathlib import Path

import httpx

LOGS = """2026-12-22T09:14:02.118Z INFO  service=orders-api request_id=7f3a GET /api/orders/8812 started
2026-12-22T09:14:07.402Z WARN  service=orders-api pool=primary checked_out=20/20 waiting=37 wait_ms=5000
2026-12-22T09:14:32.405Z ERROR service=orders-api sqlalchemy.exc.TimeoutError: QueuePool limit of size 10 overflow 10 reached, connection timed out, timeout 30.00
2026-12-22T09:14:32.409Z ERROR service=orders-api psycopg.OperationalError: connection to server at "10.0.4.12", port 5432 failed: timeout expired
2026-12-22T09:14:32.410Z ERROR service=orders-api HTTP 503 GET /api/orders/8812 duration_ms=30291
2026-12-22T09:14:33.002Z ERROR service=orders-api sqlalchemy.exc.TimeoutError: QueuePool limit of size 10 overflow 10 reached, connection timed out, timeout 30.00
2026-12-22T09:14:35.771Z WARN  service=orders-api pg_stat_activity state=idle in transaction count=18 oldest_xact_age=412s
2026-12-22T09:14:36.020Z ERROR service=checkout-worker psycopg.OperationalError: connection to server at "10.0.4.12", port 5432 failed: timeout expired
2026-12-22T09:14:40.118Z ERROR service=orders-api HTTP 503 GET /api/orders/9120 duration_ms=30044"""

INCIDENT = {
    'title': 'Orders API returning 503 during morning peak',
    'service': 'orders-api',
    'severity': 'high',
    'description': 'Checkout and order lookups started failing at 09:14 UTC after a deploy of the reporting job.',
    'logs': LOGS,
}


def main():
    base = os.environ.get('BASE_URL', 'http://127.0.0.1:8010') + '/api/v1'
    with httpx.Client(timeout=30) as client:
        incident = client.post(f'{base}/incidents', json=INCIDENT).raise_for_status().json()
        item = (
            client.post(f'{base}/incidents/{incident["id"]}/investigations', json={'allow_external_search': True})
            .raise_for_status()
            .json()
        )
        for _ in range(120):
            item = client.get(f'{base}/investigations/{item["id"]}').raise_for_status().json()
            if item['status'] not in ('pending', 'running'):
                break
            time.sleep(2)
    if item['status'] != 'awaiting_review':
        sys.exit(f'Investigation ended as {item["status"]}: {item["status_history"][-1]}')
    output = Path('docs/example_report.json')
    output.write_text(
        json.dumps({'incident': INCIDENT, 'report': item['report']}, indent=2, ensure_ascii=False) + '\n',
        encoding='utf-8',
    )
    print(json.dumps(item['report'], indent=2, ensure_ascii=False))
    print('Saved', output, '| incident', incident['id'])


if __name__ == '__main__':
    main()
