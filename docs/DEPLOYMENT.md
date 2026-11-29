# Render + Neon deployment

Prepared for a small public **demo**. No remote service has been created. Local verification is recorded in `PROGRESS.md`.

## Hosting checks — 29 November 2026

Render currently offers free web services, but they spin down after 15 idle minutes and can take about a minute to wake. Free services cannot attach persistent disks; the workspace gets 750 free instance hours each calendar month. Bandwidth and build usage also have limits. These plans suit demonstrations rather than production reliability. [Render documentation](https://render.com/docs/free).

Neon's pricing page currently lists a free allowance of 100 CU-hours and 1 GB storage per project, with compute scaling to zero after five inactive minutes. Check your account's actual quotas before enabling it; plans can change. [Neon pricing](https://neon.com/pricing). Neon supports pgvector across its plans and enables it per database with `CREATE EXTENSION IF NOT EXISTS vector`. [Neon pgvector documentation](https://neon.com/docs/extensions/pgvector).

## Deploy

1. Push the repository to GitHub, excluding `.env`, `.venv`, artifacts and credentials. GitHub Actions runs migrations, tests, real Tesseract smoke extraction, seeding and demo retrieval evaluation without paid API requests.
2. Create a Neon project/database near your Render region. Get a TLS connection URL. Use `postgresql+psycopg://` in place of `postgresql://`, retaining `sslmode=require`. Use the direct connection URL for this single-instance demo to simplify migrations. The database role initially needs permission to create the vector extension and tables.
3. Create a Render Blueprint from `render.yaml`. Review its plan and set `DATABASE_URL` as a secret. The interview default is `AUTH_ENABLED=false`; no JWT/invitation setup is needed. Everyone visiting the deployed instance shares the same workspace, so use synthetic demonstration data. Never commit database credentials.
4. Keep `DEMO_MODE=true`, `LANGSMITH_TRACING=false`, and `WEB_SEARCH_ENABLED=false`. No OpenAI or Tavily key is required. Docker applies migrations, seeds runbooks idempotently and starts Uvicorn on Render's `PORT`. Keep one instance/worker for this demonstration.
5. Check `/api/v1/health`, open `/`, and immediately test incident creation, OCR, investigation, review and history. No registration or login is needed. Reports must display the precomputed-demo label.

## Operational limits

- PostgreSQL data lives in Neon; screenshots are discarded. Docker evaluation output goes to `/tmp/incidentai-evaluation.json`.
- BackgroundTasks are in-process. Restart, deploy or idle shutdown can leave investigations `pending` or `running`; they are not recovered automatically. After confirming no worker is executing, a trusted operator can mark interrupted rows `failed` in a maintenance session and record a status-history event. Users can then start a fresh investigation within their quota. Never recover an actually active investigation.
- Review approval and embeddings share a transaction. Embedding failures roll back approval so it can be retried.
- The authentication limiter is per IP/process. It ignores untrusted forwarded headers. Hosting proxies may aggregate users under one address. Configure trusted proxies and perimeter abuse protection deliberately before broader public use.
- Free plans can sleep, suspend on quota exhaustion or lack resources for concurrent OCR. Limit concurrent users and screenshot size; choose paid resources if measurements require them.
- Application limits are not a hard $5 provider spend cap. Set project budgets/alerts. Shared demo mode is uncapped and performs no paid requests; live usage keeps the daily quota.

## Live mode

Use a private deployment for real logs. Set `DEMO_MODE=false` and `OPENAI_API_KEY`; confirm the configured `CHAT_MODEL` is available. Reseed runbooks to generate real embeddings; missing vectors are filled without duplicating text. Run `python evaluation/run_eval.py` to measure actual vector Recall@3.

Set `WEB_SEARCH_ENABLED=true` and `TAVILY_API_KEY` only if desired; each investigation still needs explicit consent. LangSmith needs a separate opt-in and key; see `SECURITY.md`. Real provider calls, live vector benchmarks, hosted deployment and actual trace delivery are not claimed verified without credentials.
