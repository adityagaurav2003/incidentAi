# HTTP 429 rate limiting

Educational synthetic runbook; not a real company incident.

## Symptoms
HTTP 429 rate limiting may degrade service availability or latency. Confirm the error in incident-specific logs before attributing a cause.

## Example logs
```text
2026-11-29T10:00:00Z HTTP 429 Too Many Requests; rate limit exceeded; Retry-After: 30
```

## Possible causes
Provider quota, burst traffic, shared credentials or retry storms.

## Troubleshooting steps
Check quota scope and Retry-After. Measure request volume and aggregate callers.
Collect timing, service metrics and recent deployment changes. Treat these possibilities as hypotheses until verified.

## Suggested remediation
Honor Retry-After, add bounded exponential backoff and reduce concurrency.
All remediation requires a human operator and a reviewed change.

## Prevention measures
Use request budgets, caching and rate-limit metrics.

