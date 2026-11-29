# High CPU usage and event-loop blocking

Educational synthetic runbook; not a real company incident.

## Symptoms
High CPU usage and event-loop blocking may degrade service availability or latency. Confirm the error in incident-specific logs before attributing a cause.

## Example logs
```text
2026-11-29T10:00:00Z WARN high CPU event loop blocked; event loop lag 3000ms
```

## Possible causes
Synchronous CPU work, catastrophic regex backtracking, large JSON operations or busy loops.

## Troubleshooting steps
Profile CPU in a safe environment. Compare event loop delay with throughput and input size.
Collect timing, service metrics and recent deployment changes. Treat these possibilities as hypotheses until verified.

## Suggested remediation
Bound input size; move CPU work to a worker thread or process after review.
All remediation requires a human operator and a reviewed change.

## Prevention measures
Budget synchronous work and monitor event-loop lag.

