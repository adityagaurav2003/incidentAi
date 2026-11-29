# JWT authentication errors

Educational synthetic runbook; not a real company incident.

## Symptoms
JWT authentication errors may degrade service availability or latency. Confirm the error in incident-specific logs before attributing a cause.

## Example logs
```text
2026-11-29T10:00:00Z ERROR InvalidTokenError: token has expired; HTTP 401 unauthorized
```

## Possible causes
Expired tokens, clock skew, wrong issuer/audience, rotated signing key or unsupported algorithm.

## Troubleshooting steps
Validate expiry and issuer/audience without logging the token. Compare server clocks and key IDs.
Collect timing, service metrics and recent deployment changes. Treat these possibilities as hypotheses until verified.

## Suggested remediation
Refresh credentials through the trusted login flow; synchronize clocks and key configuration.
All remediation requires a human operator and a reviewed change.

## Prevention measures
Test expiry and rotation; enforce algorithms and avoid logging bearer tokens.

