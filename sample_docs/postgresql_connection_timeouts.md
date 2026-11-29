# PostgreSQL connection timeouts

Educational synthetic runbook; not a real company incident.

## Symptoms
PostgreSQL connection timeouts may degrade service availability or latency. Confirm the error in incident-specific logs before attributing a cause.

## Example logs
```text
2026-11-29T10:00:00Z ERROR psycopg.OperationalError: connection timed out
```

## Possible causes
Connection pool saturation, network loss, database restart, or max_connections exhaustion.

## Troubleshooting steps
Inspect pg_stat_activity and pool wait metrics. Check reachability from the service network and correlate database restarts.
Collect timing, service metrics and recent deployment changes. Treat these possibilities as hypotheses until verified.

## Suggested remediation
Close leaked sessions; tune pool and timeouts only after measuring capacity.
All remediation requires a human operator and a reviewed change.

## Prevention measures
Use connection context managers, bounded pools and saturation alerts.

