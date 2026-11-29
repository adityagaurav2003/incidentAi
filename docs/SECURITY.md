# Security and privacy

## Default interview workspace

`AUTH_ENABLED=false` opens one shared workspace without signup/signin, invitation codes, tokens or Swagger authorization. Anyone who can reach this instance can create and review its shared records. A stable internal owner preserves foreign keys, review decisions and searchable history. Existing account-owned incidents are preserved separately. No JWT or invite secret is needed. Demo runs are uncapped because they use no paid providers; live runs retain a shared five-run daily quota. Use synthetic data for this interview instance.

The account isolation, JWT and invitation controls below describe optional legacy **secured API mode** (`AUTH_ENABLED=true`), whose regression tests are retained. The dashboard itself no longer contains a login form. MCP uses the shared owner by default and only checks a JWT when secured mode is explicitly enabled.

## Data boundaries

Shared services enforce incident/investigation ownership. Other owners receive 404, including administrators. Approved history retains owner and incident FKs and stays private; only shared runbooks have null owners. Retrieval rechecks approval and excludes rejected/unapproved history. Demo sources are excluded from live retrieval. Human approval does not prove the cause; history remains untrusted evidence.

Invite registration always creates a user role. Passwords use Argon2. JWTs require HS256 signature, expiry, subject, issued-at, issuer and audience. Default lifetime is 30 minutes. Browser tokens stay in memory; logout clears them. Early revocation and password recovery are not implemented.

## Input and cost controls

- Logs: 100,000 characters; at most the first 16,000 enter model context. Title, service, description and feedback have bounds. Unknown request fields are rejected.
- HTTP bodies: 16 KB for auth, 6 MB for other mutations, enforced while streaming without trusting Content-Length. Auth: 20 requests/IP/minute in one process.
- OCR: 5 MB, 12 MP, 6000 pixels/side, content/corruption checks, EXIF orientation and a 10-second limit. Multipart temporaries are closed; images are not stored in PostgreSQL.
- Investigations: five starts/user/UTC day including revisions, serialized using a database user-row lock. Two revisions maximum. Configurable output cap, 30-second default LLM timeout, at most two malformed-output attempts; no chat transport retries and one embedding transport retry.
- Web: two insufficient internal retrievals, live mode, server enablement, credentials and explicit user consent required. Queries contain only fixed technical categories; unknown terms produce no query. At most two requests/three results each, four-second HTTP timeouts, official HTTPS domains and no arbitrary fetching or recursive browsing.

## Prompt injection and evidence

The system prompt marks logs, feedback, prior reports and retrieved text as untrusted data. No execution/remediation tool exists. Citation IDs/document IDs/URLs/excerpts must match retrieved sources. Invalid citations are removed. Observations are rewritten to exact log excerpts; unsupported claims become unverified hypotheses. Potential causes are labeled hypotheses, and weak evidence reduces confidence. Provenance checks do not establish semantic entailment; faithfulness evaluation remains future work.

The UI uses text nodes and `textContent` for untrusted data and validates external link protocols. Dashboard headers restrict scripts, framing and referrers. Bearer headers, rather than automatically submitted cookies, carry authentication; cross-origin access is not enabled.

## LangSmith

Tracing is disabled by default. Official tracing contexts hide inputs/outputs. An SDK buffered-operation hook removes serialized arguments, raw errors, tags and arbitrary metadata before sending. It permits only investigation IDs and numeric OCR/search/token statistics. Screenshots, logs, prompts, model text and excerpts are withheld. Node names, latency and generic error outcomes remain available. Token usage is recorded when the model supplies it.

Initialization failure disables tracing. Asynchronous send failures do not restart investigations. Development uses synthetic logs. Use a separate synthetic-only environment for text-level debugging; never remove privacy controls on real incidents. Local tests exercise privacy/failure behavior; account delivery needs credentials. [LangSmith privacy guidance](https://docs.langchain.com/langsmith/mask-inputs-outputs).

## MCP trust

`python -m app.mcp_server` exposes stdio-only `search_runbooks` and `get_incident_details`. The trusted launcher sets `MCP_ACCESS_TOKEN` to an expiring user JWT. Each call authenticates, validates input and uses shared owner-scoped services. No command or mutation tool is exposed. Protect launcher environment/DB credentials and do not bridge to an unauthenticated network endpoint. Prefer a separate read-only DB role for deployed MCP clients.

## Remaining limits

Use TLS, least-privilege credentials and backups. Rotate exposed secrets. The in-memory limiter resets on restart and does not replace perimeter protection. Body limits do not replace ingress connection/read timeouts. No production security audit is claimed. Token revocation, centralized abuse controls, audit retention and durable execution remain future work. No durable queue is included.
