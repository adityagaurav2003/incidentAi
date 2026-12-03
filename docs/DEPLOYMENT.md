# Render deployment

1. Push the project to GitHub, excluding .env and credentials.
2. Create persistent PostgreSQL supporting pgvector (for example Neon). Use its direct TLS URL with postgresql+psycopg:// and sslmode=require.
3. Create a Render Blueprint using render.yaml.
4. Set DATABASE_URL and OPENAI_API_KEY as private environment variables. The Blueprint enables web fallback, uses gpt-4.1-mini, caps report output at 1200 tokens and uses one shared workspace.
5. Deploy, check /api/v1/health and open /. Startup applies migrations and seeds real embeddings.

All visitors share saved incidents and completed live history. Rejection excludes reports from lookups. Five starts/revisions per UTC day apply across visitors. The API key stays on the server.

Local and Render history match only when both use the same database, or local data is migrated. A new empty database starts with runbooks, not local incident history.

Existing Render services may retain manually configured environment values. Remove obsolete DEMO_MODE and TAVILY_API_KEY, set WEB_SEARCH_ENABLED=true, and redeploy. No Tavily key is needed. Local .env does not configure Render.

Free hosting may idle or restart. Background investigations are not recovered after restart. Data must live in persistent hosted PostgreSQL. Web search, model calls and embeddings cost money; use provider project spending controls. No hosted deployment or paid provider verification is claimed.

Set LANGSMITH_API_KEY privately, LANGSMITH_TRACING=true and LANGSMITH_PROJECT=IncidentAI to enable traces. The Blueprint declares the LangSmith key as a secret. The app runs without tracing until a key is supplied. A rebuild/redeploy applies migration 0003 to remove old credential columns; incident IDs and records remain.

After deploying, run python evaluation/run_eval.py from a Render shell to evaluate live retrieval. It consumes embedding requests, prints results and sends numeric metrics to LangSmith when enabled. On plans without shell access, run the same script locally against the hosted DATABASE_URL and OpenAI key.
If trace uploads return 403 Forbidden, check the API key permissions, workspace and region. Set LANGSMITH_WORKSPACE_ID from LangSmith Settings. LANGSMITH_ENDPOINT must match the account region: https://api.smith.langchain.com (US), https://eu.api.smith.langchain.com (EU), or https://apac.api.smith.langchain.com (APAC). Recreate the app container after editing .env; restart alone does not reload environment values.
