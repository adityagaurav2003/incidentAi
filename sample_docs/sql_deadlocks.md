# SQL deadlocks

Educational synthetic runbook; not a real company incident.

## Symptoms
SQL deadlocks may degrade service availability or latency. Confirm the error in incident-specific logs before attributing a cause.

## Example logs
```text
2026-11-29T10:00:00Z ERROR deadlock detected SQLSTATE 40P01
```

## Possible causes
Transactions acquire shared rows in inconsistent order or hold locks too long.

## Troubleshooting steps
Read the PostgreSQL deadlock detail and affected statements. Inspect transaction order and duration.
Collect timing, service metrics and recent deployment changes. Treat these possibilities as hypotheses until verified.

## Suggested remediation
Use consistent lock ordering and short transactions; retry the full transaction with bounded jitter.
All remediation requires a human operator and a reviewed change.

## Prevention measures
Test concurrent updates and monitor lock waits.

