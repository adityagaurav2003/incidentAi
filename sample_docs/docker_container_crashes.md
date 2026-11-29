# Docker container crashes

Educational synthetic runbook; not a real company incident.

## Symptoms
Docker container crashes may degrade service availability or latency. Confirm the error in incident-specific logs before attributing a cause.

## Example logs
```text
2026-11-29T10:00:00Z ERROR container exited with code 1; exec format error; CrashLoop
```

## Possible causes
Invalid startup configuration, wrong image architecture, missing dependency or memory exhaustion.

## Troubleshooting steps
Inspect exit code and previous container logs. Compare image platform, configuration and memory limits.
Collect timing, service metrics and recent deployment changes. Treat these possibilities as hypotheses until verified.

## Suggested remediation
Fix the verified startup error, rebuild the correct architecture or address memory use.
All remediation requires a human operator and a reviewed change.

## Prevention measures
Validate configuration at startup and use readiness checks.

