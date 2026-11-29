# IncidentAI

**Interview setup:** the dashboard opens directly into a shared workspace. No signup, signin, invitation code or bearer token is needed. `AUTH_ENABLED=false` is the default. Demo investigations can be repeated without a daily cap; live API usage retains the five-run daily budget limit.

**Evidence-led software incident investigations with human review.** FastAPI, one LangGraph workflow, PostgreSQL/pgvector retrieval, local OCR, optional official-documentation search, a browser dashboard, and read-only MCP tools.

All five development phases are implemented. The default **demo mode** uses clearly labeled precomputed reports without paid APIs. Live mode uses the actual OpenAI investigation pipeline. [PROGRESS.md](PROGRESS.md) records executed verification and external-service limitations.

## Problem, value and example

Backend failures leave developers with scattered logs, generic documentation and forgotten fixes. IncidentAI combines those sources and preserves the investigation and human decision.

For example, an orders API logs PostgreSQL timeouts. A developer pastes logs or uploads a screenshot, corrects the OCR text and starts an investigation. Internal runbooks and the developer's approved history supply context. After two insufficient retrievals, optional consented search adds official documentation. The report separates exact observations from hypotheses, cites sources, identifies missing information and recommends diagnostics. A human approves, rejects or requests revision. This is an educational example, not fabricated company history.

Compared with pasting logs into a general-purpose LLM, IncidentAI adds controlled internal context, private approved memory, citation provenance checks, bounded tools, OCR editing, persisted history, review decisions and optional execution traces. It never executes remediation commands.

## Architecture and technology

```mermaid
flowchart LR
  UI[HTML / CSS / vanilla JS] --> API[FastAPI + Pydantic + JWT]
  API --> OCR[Local Tesseract / Pillow]
  API --> Review[Human review]
  API --> Tasks[BackgroundTasks]
  Tasks --> Graph[Single LangGraph workflow]
  Graph --> RAG[Custom RAG]
  RAG --> DB[(PostgreSQL + pgvector)]
  Graph --> LLM[LangChain / OpenAI]
  Graph --> Search[Optional Tavily official docs]
  Graph -. private traces .-> Smith[LangSmith]
  Review --> RAG
  Review --> DB
  MCP[Read-only stdio MCP] --> RAG
  MCP --> Services[Shared authorization services]
  Services --> DB
```

Python 3.12, FastAPI, Pydantic, SQLAlchemy 2, Psycopg 3, Alembic, PostgreSQL 16, pgvector, Argon2/pwdlib, PyJWT, LangGraph, langchain-openai, LangSmith, Pillow, pytesseract/Tesseract, HTTPX, official Python MCP SDK, pytest, Docker Compose and GitHub Actions. Frontend: HTML/CSS/vanilla JavaScript, no build system.

No Redis, Celery, Kafka, RabbitMQ infrastructure, React, Kubernetes or independent agent fleet is used. Runbooks discuss external systems without deploying them.

## Local setup and Docker

Configure the project's `.env` directly. It contains the existing local settings and application defaults. Set `POSTGRES_PASSWORD`, use a URL-safe DB password and keep host `DATABASE_URL` consistent. Keep `AUTH_ENABLED=false` and `DEMO_MODE=true` for the interview workflow. JWT and invitation secrets are not required. Keep `.env` private; it remains excluded from version control.

```powershell
docker compose up --build -d
docker compose logs api
```

Docker installs Tesseract, applies migrations, seeds runbooks idempotently and starts the API. Database data persists in a named volume. Default dashboard: http://localhost:8000/; Swagger: `/docs`; readiness: `/api/v1/health`.

This workspace already has generated database credentials in ignored `.env`, with **API_PORT=8010** and **POSTGRES_PORT=55433** because defaults were occupied. Open **http://localhost:8010/** and create an incident immediately. Never commit `.env`. Published ports bind to localhost. `docker compose down` retains DB data.

Python development on Windows:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
docker compose up -d db
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe scripts/seed_runbooks.py
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8011
```

Install Tesseract locally or use Docker for OCR. Host `DATABASE_URL` uses `127.0.0.1`; Compose overrides the hostname to `db`. When changing `POSTGRES_PORT`, update the host URL too. Run commands from the repository root. Linux uses `python`/`python3` and `.venv/bin/python`.

## LangGraph workflow

```mermaid
flowchart TD
  Start --> Analyze[Deterministic log analysis]
  Analyze --> Internal[Internal evidence retrieval]
  Internal --> Quality{Sufficient?}
  Quality -- yes --> Model[Structured investigation]
  Quality -- no --> Retry[Broaden retrieval once]
  Retry --> Second{Sufficient now?}
  Second -- yes --> Model
  Second -- no --> Allowed{Web enabled + consent + live mode?}
  Allowed -- yes --> Web[Up to 2 official-docs searches]
  Allowed -- no --> Model
  Web --> Model
  Model --> Verify[Verify evidence]
  Verify --> Save[Save awaiting_review]
  Save --> Human[Human decision]
  Human -- approve --> History[Private approved-history index]
  Human -- reject --> Rejected[Never indexed]
  Human -- revise, max 2 --> Fresh[Fresh run with logs / prior report / feedback]
  Fresh --> Analyze
```

There is one broader retrieval retry and a recursion limit of 16. Malformed output gets at most two model attempts. Background execution uses its own database session. **FastAPI BackgroundTasks do not survive crashes, restarts or deployment.** No graph waits indefinitely for human review and no durable job queue is used.

## RAG and approved history

Markdown/TXT ingestion normalizes text, creates 1200-character chunks with 180-character overlap, hashes for deduplication and batches embeddings. Live retrieval uses 1536-dimensional `text-embedding-3-small` vectors, cosine similarity, default top-k 3 (maximum 5) and relevance threshold 0.35. Exact vector search suits this small corpus; approximate indexing should follow measurement.

```powershell
python scripts/seed_runbooks.py
```

Ten synthetic runbooks in `sample_docs/` cover PostgreSQL timeouts, JWT errors, gateway timeouts, Node OOM, CPU/event-loop blocking, Redis connections, RabbitMQ consumers, SQL deadlocks, Docker crashes and HTTP 429. Each includes symptoms, example logs, causes, diagnostics, remediation and prevention. Custom trusted documents can use `app.services.knowledge.ingest_file(db, Path(...))` in a committed session. Repeated seeding avoids duplicates; switching to live mode fills missing vectors.

Only approved investigations enter searchable history, retaining owner and incident references. In the default shared workspace, all visitors use one internal owner and see the same workspace records. Existing account-owned data stays separate and is not deleted or merged. Rejected reports never enter reusable history, and demo histories are excluded from live retrieval.

## OCR processing

Local Tesseract validates actual PNG/JPEG/WEBP contents, file size (5 MB), corruption, decompression and dimensions (12 MP, 6000 pixels/side). It applies EXIF orientation correction, grayscale/autocontrast and a 10-second timeout. The UI previews editable text before submission. Empty/unreadable images receive feedback. Screenshots are discarded; OpenAI is never used for OCR.

## Secure web-search fallback

Tavily is optional and disabled by default. It requires live mode, server enablement, credentials, explicit user consent and two insufficient internal retrievals. Queries use fixed technical categories only, never arbitrary log substrings, credentials, private IPs or hostnames. At most two requests return three results each with four-second HTTP timeouts and official HTTPS domains. No arbitrary URL fetching or recursive browsing occurs. Provider failures leave the report uncertain. [Tavily API](https://docs.tavily.com/documentation/api-reference/endpoint/search).

## Reports, evidence and human review

Pydantic reports contain summary, errors, potential causes, observations, hypotheses, separate internal/external sources, qualitative confidence/explanation, diagnostics, remediation and missing information.

Internal sources carry title/document ID/chunk ID/excerpt; external sources carry title/URL/excerpt. IDs, URLs and excerpts must match retrieved material. Invalid citations are removed. Observations use exact incident log text; potential causes stay labeled hypotheses. Generic docs do not prove the cause, and provenance validation does not prove semantic entailment.

Approval and indexing are atomic; embedding failure rolls approval back. Rejection excludes reusable knowledge. Revision requires notes, uses original logs plus previous report/feedback, and permits two revisions. Duplicate/unauthorized actions are rejected. Decisions and transitions persist. The latest report replaces the previous report on that investigation; separate investigations and revision events remain available.

## MCP integration

The official SDK's stdio server exposes only `search_runbooks(query,k)` and `get_incident_details(incident_id)`. It uses the same shared workspace without a token by default. Query length, k and UUIDs are validated. No commands/write tools exist. The internal graph calls Python services directly. Optional legacy secured API mode still validates a launcher-supplied `MCP_ACCESS_TOKEN`.

```powershell
python -m app.mcp_server
```

Example launcher; replace placeholders locally and never commit credentials:

```json
{"mcpServers":{"incidentai":{"command":"/absolute/path/.venv/bin/python","args":["-m","app.mcp_server"],"cwd":"/absolute/project"}}}
```

Do not expose the process through an unauthenticated network bridge. [Official SDK](https://github.com/modelcontextprotocol/python-sdk).

## LangSmith observability

Opt in with `LANGSMITH_TRACING=true`, a private `LANGSMITH_API_KEY` and `LANGSMITH_PROJECT=IncidentAI`. Official integration traces investigations, nodes, model/tool latency and failures with investigation IDs. Inputs/outputs are hidden; an SDK send hook removes serialized arguments, raw errors and arbitrary metadata. Only safe IDs and numeric OCR/search/token statistics remain. Token usage is recorded when available; no extra model calls are made for tracing. Sending failures do not restart work.

See [security controls](docs/SECURITY.md) and [LangSmith privacy guidance](https://docs.langchain.com/langsmith/mask-inputs-outputs). Delivery to an actual account requires credentials and is not claimed locally verified.

## API endpoints

| Method | Endpoint | Behavior |
|---|---|---|
| POST | `/api/v1/incidents` | Create owned incident, 201 |
| GET | `/api/v1/incidents` | Pagination, severity/status filter |
| GET | `/api/v1/incidents/{id}` | Owned details |
| POST | `/api/v1/incidents/{id}/investigations` | Start, 202; optional allow_external_search |
| GET | `/api/v1/incidents/{id}/investigations` | Latest 100 investigations |
| GET | `/api/v1/investigations/{id}` | Poll status/report |
| POST | `/api/v1/investigations/{id}/review` | approve/reject/request_revision, notes |
| POST | `/api/v1/ocr/extract` | Multipart image; no signin needed |
| GET | `/api/v1/health` | Database readiness |
| GET | `/api/v1/config` | Safe public mode flags |

No authentication header is required in the default interview setup. Signup/signin endpoints and Swagger authorization requirements are absent. List parameters: limit (1–100, default 20), offset (0+), severity and investigation status. Errors have a structured error object with sanitized field details. Legacy secured API support can be explicitly enabled with `AUTH_ENABLED=true` and configured JWT/invite secrets; the browser dashboard is designed for the shared workspace.

```json
{"title":"Orders API timeouts","description":"Synthetic incident","service":"orders-api","severity":"high","logs":"ERROR psycopg.OperationalError: connection timed out"}
```

States: pending, running, awaiting_review, approved, rejected, failed. Missing/other owners' IDs both return 404. Registration cannot grant admin, and admin does not bypass ownership.

## Database and migrations

| Table | Data |
|---|---|
| users | UUID, unique email, hash, role, timestamp |
| incidents | UUID, owner FK, context/service/severity/logs, timestamp |
| investigations | UUID, incident FK, state, JSONB report/history, revisions, timestamps |
| review_decisions | UUID, investigation/reviewer FKs, decision/notes, timestamp |
| knowledge_documents | UUID, title/source/hash, optional owner/incident FKs, timestamp |
| document_chunks | UUID, document FK, content, vector(1536), JSONB metadata |

Foreign keys, unique emails/hashes, state/revision checks and ownership/time/status indexes are migration-managed. `0001` creates the foundation/vector extension; `0002` adds private-history ownership. ORM writes update investigation timestamps; direct SQL writers must do so explicitly.

```powershell
python -m alembic upgrade head
python -m alembic current
python -m alembic check
```

Downgrades remove data; use disposable databases. The potentially shared extension remains installed.

## Environment variables and costs

| Variable | Default/purpose |
|---|---|
| DATABASE_URL | Required PostgreSQL SQLAlchemy URL |
| POSTGRES_USER/PASSWORD/DB, POSTGRES_PORT | Compose database; port 5432 |
| API_PORT | Local API; 8000 |
| AUTH_ENABLED | false; shared workspace, no account setup |
| JWT_SECRET / REGISTRATION_INVITE_CODE | Only required for optional secured API mode |
| ACCESS_TOKEN_EXPIRE_MINUTES | 30 |
| DEMO_MODE | true; no OpenAI/Tavily calls |
| OPENAI_API_KEY / CHAT_MODEL | Live key / gpt-4.1-mini |
| EMBEDDING_MODEL | text-embedding-3-small, 1536 dimensions |
| RAG_TOP_K / RELEVANCE_THRESHOLD | 3 / 0.35 |
| MAX_OUTPUT_TOKENS / LLM_TIMEOUT_SECONDS | 1800 / 30 |
| MAX_INVESTIGATIONS_PER_DAY | 5 maximum in live/secured mode; free shared demos uncapped |
| AUTH_REQUESTS_PER_MINUTE | 20 per IP/process |
| WEB_SEARCH_ENABLED / TAVILY_API_KEY | false / empty |
| LANGSMITH_TRACING / LANGSMITH_API_KEY / LANGSMITH_PROJECT | false / empty / IncidentAI |
| MCP_ACCESS_TOKEN | Empty; trusted user JWT |
| TEST_DATABASE_URL | Dedicated DB ending _test |
| EVAL_OUTPUT | Local file; Docker uses /tmp/incidentai-evaluation.json |

For the approximately $5 budget, use a dedicated OpenAI project and provider spending controls/alerts. Compact prompts, 16,000-character log context, top-k/output caps, batched/deduplicated embeddings, bounded retries and daily quotas limit work; they do not guarantee a billing ceiling. Demo reports are precomputed samples, never live findings. Real mode runs the actual pipeline.

## Tests and evaluation

```powershell
docker compose -f compose.test.yaml up -d --wait
.\.venv\Scripts\python.exe -m pytest -q
docker compose exec -T api python scripts/verify_ocr.py
docker compose exec -T api python evaluation/run_eval.py
```

Tests use real PostgreSQL/pgvector on port 55432 with transaction rollback isolation. Paid APIs are mocked and official MCP stdio is exercised. Optional browser check: `python scripts/verify_browser.py`, using Playwright, installed Windows Edge and the demo stack. It leaves synthetic data and ignored screenshots in `artifacts/`.

The JSONL dataset has ten labeled retrieval examples plus two without matching knowledge. The evaluator reports its actual mode. Checked-in **demo lexical Recall@3 is 10/10 = 1.0** on closely matching educational examples, not a general benchmark. Live vector Recall@3 needs a separately measured credentialed run. Root-cause accuracy, faithfulness and citation entailment are not claimed.

GitHub Actions starts pgvector, checks/applies migrations, runs pytest, real OCR, seeding and demo evaluation. Remote CI requires pushing to GitHub. Actual final counts are in [PROGRESS.md](PROGRESS.md).

## Deployment, security, limitations and future work

[Render + Neon deployment](docs/DEPLOYMENT.md) covers the Blueprint, TLS URL, secrets, public-demo defaults and plan limits checked on 29 November 2026. No remote deployment is claimed without an account/deployment result. [Security and privacy](docs/SECURITY.md) covers auth, uploads, query controls, prompt injection, tracing and MCP trust.

BackgroundTasks are not durable. The abuse limiter is per process and resets on restart. Tokens cannot be revoked early. Model context truncates long logs; OCR can be imperfect; provenance does not prove a claim. Live providers/traces need credentials. Free hosting is not a production reliability guarantee.

Future improvements: broader retrieval datasets, semantic faithfulness evaluation, token/account recovery, stronger perimeter controls, measured vector indexing and deployment-specific background recovery. Preserve the single clear workflow unless measured requirements justify more complexity.
