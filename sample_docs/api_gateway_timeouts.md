# API gateway timeouts

Educational synthetic runbook; not a real company incident.

## Symptoms
API gateway timeouts may degrade service availability or latency. Confirm the error in incident-specific logs before attributing a cause.

## Example logs
```text
2026-11-29T10:00:00Z HTTP 504 Gateway Timeout: upstream request timed out
```

## Possible causes
Slow dependencies, request overload, gateway timeout mismatch or unavailable upstream.

## Troubleshooting steps
Compare proxy duration with upstream traces. Inspect dependency latency and concurrent request counts.
Collect timing, service metrics and recent deployment changes. Treat these possibilities as hypotheses until verified.

## Suggested remediation
Fix the slow dependency or apply bounded backpressure; review timeout budgets.
All remediation requires a human operator and a reviewed change.

## Prevention measures
Set latency alerts and propagate cancellation.

