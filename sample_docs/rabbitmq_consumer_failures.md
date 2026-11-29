# RabbitMQ consumer failures

Educational synthetic runbook; not a real company incident.

## Symptoms
RabbitMQ consumer failures may degrade service availability or latency. Confirm the error in incident-specific logs before attributing a cause.

## Example logs
```text
2026-11-29T10:00:00Z ERROR RabbitMQ PRECONDITION_FAILED unknown delivery tag; consumer cancelled
```

## Possible causes
Invalid acknowledgments, channel closure, permissions, heartbeat failure or missing queue.

## Troubleshooting steps
Inspect channel-close reason and consumer logs. Verify queue existence, permissions and acknowledgment ownership.
Collect timing, service metrics and recent deployment changes. Treat these possibilities as hypotheses until verified.

## Suggested remediation
Acknowledge on the original channel; reconnect safely and handle duplicate deliveries.
All remediation requires a human operator and a reviewed change.

## Prevention measures
Use idempotent handlers and monitor unacknowledged deliveries.

