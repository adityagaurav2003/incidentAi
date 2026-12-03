# Data and observability

The application has one shared workspace. All visitors can create, view, review and delete its incidents. There are no accounts, passwords, tokens, registration endpoints or MCP process. Stable internal owner IDs preserve foreign keys and historical records.

Incidents and reports live in PostgreSQL. Completed live reports are indexed before review and can contain unverified hypotheses. Rejected reports are excluded from retrieval. Deleting an incident removes its investigations, reviews and indexed history through foreign-key cascades. Runbooks remain.

OpenAI receives bounded log context and retrieved evidence for reports, and text for embeddings. External search receives allowlisted technical categories rather than raw logs, hostnames or credentials. Search only runs after two insufficient internal retrievals and when enabled in the request and server settings. It uses one bounded OpenAI search request restricted to official documentation.

LangSmith tracing requires LANGSMITH_TRACING=true and a private LANGSMITH_API_KEY. The integration hides inputs and outputs and redacts serialized arguments, raw errors and arbitrary metadata. Only IDs and allowlisted numeric metrics are retained, including retrieval evaluation metrics. Failed telemetry does not rerun investigations.

Keep .env, database credentials and provider keys private. Keys stay on the server. Upload processing validates actual image contents, size and dimensions, uses a Tesseract timeout and discards screenshots. Request body limits and response security headers remain enabled. Reports never execute remediation commands.

Background tasks are in-process and are not recovered after a crash or restart. The shared daily investigation quota limits usage but is not a provider billing ceiling. Retrieval evaluation is explicitly invoked and has embedding costs outside that investigation quota.
