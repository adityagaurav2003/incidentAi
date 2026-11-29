# Node.js memory leaks and OOM failures

Educational synthetic runbook; not a real company incident.

## Symptoms
Node.js memory leaks and OOM failures may degrade service availability or latency. Confirm the error in incident-specific logs before attributing a cause.

## Example logs
```text
2026-11-29T10:00:00Z FATAL ERROR: Reached heap limit Allocation failed - JavaScript heap out of memory; OOMKilled
```

## Possible causes
Unbounded caches, retained objects, oversized batches or low container memory.

## Troubleshooting steps
Compare RSS, heap use and container limits. Use a staging heap snapshot and check cache growth.
Collect timing, service metrics and recent deployment changes. Treat these possibilities as hypotheses until verified.

## Suggested remediation
Bound caches and batch sizes; repair retained references; change memory limits after profiling.
All remediation requires a human operator and a reviewed change.

## Prevention measures
Load-test sustained traffic and monitor heap growth.

