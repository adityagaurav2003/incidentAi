# Shared workspace cleanup — 3 December 2026

MCP and authentication code, dependencies and runtime configuration have been removed. Migration 0003 drops credential columns and preserves internal owner IDs, incidents and reports. LangSmith is enabled in configuration and activates once LANGSMITH_API_KEY is supplied. Retrieval evaluation remains explicitly invoked; it writes measured Recall@3 and unmatched-query diagnostics and can trace numeric metrics to LangSmith.

Verification: 75 tests passed with mocked paid providers on isolated PostgreSQL, including migration, shared history, deletion cascades, report review, retrieval evaluation output and trace redaction. Live LangSmith delivery, paid evaluation results and remote redeployment require credentials and are not claimed verified.

---

# Live portfolio update — 3 December 2026

The current app uses live OpenAI analysis only. Older demo-mode notes below describe historical work. Shared completed live reports are automatically indexed before review; rejection excludes them. OpenAI Responses web search replaces Tavily and uses the same server-side key. Defaults: gpt-4.1-mini, 1200 report output tokens, 8000 log context characters, one bounded search request, five starts/revisions per workspace per UTC day. Render configuration and local ignored settings now use this path.

Verification: 97 tests passed in Docker with paid providers mocked and an isolated PostgreSQL test database. No paid provider call or remote Render deployment was performed. The local Windows virtual environment points to a missing Python installation, so verification used the existing Docker Python environment. Add OPENAI_API_KEY before rebuilding/redeploying.

---

# IncidentAI progress

## Configuration cleanup — 30 November 2026

Removed `.env.example` at the user's request. Missing application defaults were copied into the existing `.env`, preserving every existing value and credential. README setup now points directly to `.env`, which remains ignored by version control. Earlier references below are historical file-change records. Verified that the active environment values were preserved; no application code changed.

## Latest change — interview workspace without signup/signin

The user requested removing authentication friction for interviews. The dashboard now opens directly into a shared workspace with no login/register/logout controls, invitation code or token setup. `AUTH_ENABLED=false` is the default; registration/login routes and Swagger bearer requirements are absent in this mode. A stable internal workspace owner preserves existing FK, review and retrieval services. Older account-owned data is preserved separately, without deleting or exposing it through the shared workspace.

Incident creation, history, OCR, investigations, reviews and MCP all use the shared owner. Free precomputed shared demos have no daily cap; live/provider-backed runs retain the daily budget limit. Optional secured API support and its existing regression tests remain available behind explicit `AUTH_ENABLED=true`, but no authentication UI remains in the dashboard. Auth secrets are optional for the default setup. README, environment examples and deployment guidance have been updated.

Changed files: `app/core/{config.py,security.py}`, `app/api/routes.py`, `app/main.py`, `app/services/investigations.py`, `app/mcp_server.py`, `app/static/{index.html,app.js}`, `compose.yaml`, `render.yaml`, `.env.example`, `tests/{conftest.py,test_shared_workspace.py}`, `scripts/verify_browser.py`, `README.md`, `docs/{SECURITY.md,DEPLOYMENT.md}` and this progress record.

Verification: **98 tests passed in 25.77s**. JavaScript syntax passed. Actual Edge on a temporary Docker instance passed direct workspace access, real OCR preview, safe text rendering, investigation polling, revision, approval, rejection, persistent history after page reload and mobile layout, with zero JavaScript errors. The existing manually run app at **http://localhost:8010/** was independently checked: config reports auth disabled, incident listing works without a token, and the OpenAPI schema has no signup/signin endpoints. The user's manual server was left running.

The manual instance did not extract screenshot text during its browser check; full OCR was verified using the Docker image's Tesseract on temporary port 8012. This is separate from removing authentication. The temporary verification container and isolated test DB are stopped afterward. Shared interview data is visible to all visitors reaching that instance; use synthetic incidents. No migration or deletion of existing data was required.

The five-phase results below are the historical baseline before this interview simplification.

**Five-phase baseline: all five phases implemented; local verification complete.** Dashboard: http://localhost:8010/. Baseline suite: **90 passed in 21.93s**. Real browser lifecycle, Tesseract OCR, MCP stdio, vector retrieval with mocked embeddings, redacted LangSmith SDK traces with an offline sink, Docker startup and the full migration cycle passed. Real paid-provider delivery, live embedding benchmarks, remote GitHub Actions and hosted deployment require external accounts/credentials and are not claimed verified.

## Full-project continuation

The user authorized completion of all remaining phases on 29 November 2026, superseding the earlier instruction to wait between phases. Phase 1 below is retained as the historical verification record.

## Phase 2 — implemented and verified locally

- Added one conditional LangGraph workflow, deterministic error parsing, one broader retrieval retry, bounded structured-output retries, source verification, background execution, persisted reports and investigation/history APIs.
- Added normalized Markdown/TXT ingestion, overlapping chunks, batched OpenAI embeddings, pgvector cosine retrieval, hash deduplication, ten educational runbooks, idempotent seeding, and owner-scoped approved-history visibility. Migration `0002` adds private history ownership.
- Added optional official LangSmith integration with hidden payloads and a send hook that removes serialized arguments, raw errors, inputs and outputs. Tracing is disabled by default and failures do not trigger a second investigation.
- Added explicit demo reports to support later cost-free end-to-end verification. Demo retrieval is lexical and live retrieval uses OpenAI embeddings plus pgvector.
- Created/modified: `app/ai/*`, `app/services/knowledge.py`, `app/services/investigations.py`, `app/schemas/investigation.py`, `app/api/investigations.py`, `app/main.py`, `app/core/config.py`, `app/models/entities.py`, `migrations/versions/0002_knowledge_privacy.py`, `requirements.txt`, `sample_docs/*.md`, `scripts/seed_runbooks.py`, `evaluation/{dataset.jsonl,run_eval.py,results.json}`, `tests/{test_ai.py,test_investigations.py}`.
- Verification: **56 tests passed in 11.92s**; `alembic upgrade head` and `alembic check` passed; repeated seeding succeeded without duplicate content. Mocked embeddings exercise actual PostgreSQL vector search. Background persistence, failure transitions and cross-user history isolation passed.
- Measured demo lexical Recall@3: **10/10 = 1.0**, plus two unmatched examples with top scores below the default 0.35 relevance threshold. Stored in `evaluation/results.json`. This is not an OpenAI vector benchmark.
- Limits: no supplied OpenAI/LangSmith credentials, so paid model execution, real embedding Recall@3 and dashboard trace delivery are not claimed as verified. SDK tracing privacy/failure handling and live-mode vector retrieval are tested locally with mocks. BackgroundTasks do not survive crashes/restarts.
- Verify with `python scripts/seed_runbooks.py`, `python evaluation/run_eval.py`, and `python -m pytest -q`. Next: Phase 3 OCR and secure optional web search.

## Phase 3 — implemented and verified

- Added local OCR with actual PNG/JPEG/WEBP content checks, 5 MB upload limit, 12 MP/6000-pixel dimension limits, corruption checks, EXIF orientation correction, grayscale/autocontrast preprocessing, 10-second timeout, editable text responses and no persistent image storage.
- Integrated conditional Tavily fallback after both internal retrieval attempts, only when enabled and explicitly allowed. Queries contain fixed technical categories only, never raw log substrings. At most two searches and three results/search, fixed official-domain allowlist, HTTPS URL validation, four-second HTTP timeouts, no browsing and graceful provider/key failure handling.
- Internal and external citations are verified against retrieved IDs/URLs and exact excerpts. Web snippets do not establish the actual root cause. Safe OCR dimensions and search counts/latency can be traced without payloads.
- Created/modified: `app/services/{ocr.py,web_search.py,investigations.py}`, `app/api/ocr.py`, `app/main.py`, `app/ai/{tracing.py,workflow.py}`, `Dockerfile`, `scripts/verify_ocr.py`, `tests/test_ocr_search.py`.
- Verification: **71 tests passed in 20.41s**. Actual Tesseract in the built Docker image extracted **ERROR connection timeout** from a generated synthetic image. Search authorization, query privacy, limits, provider failures, source separation and OCR limits passed automated tests.
- Limits: Tavily delivery is mocked because no provider credential was supplied. OCR quality varies by screenshot; users must review extracted text. Verify actual OCR with `python scripts/verify_ocr.py` in the Docker image. Next: Phase 4 review, MCP and frontend.

## Phase 4 — implemented and verified

- Added locked human-review transitions, atomic approval/indexing, rejected-report exclusion, duplicate review rejection, two bounded revisions using original logs/previous report/notes, persistent decisions and revision quota accounting.
- Added official Python MCP SDK stdio server with two read-only tools, Pydantic constraints, expiring launcher-provided JWT authorization and shared owner-scoped services. Internal LangGraph uses Python services directly.
- Added a responsive HTML/CSS/vanilla JavaScript dashboard with invite registration/login, incident creation, screenshot OCR preview/editing, severity filters/pagination, polling, source-separated report display, review actions and incident/report history. Tokens are in memory and untrusted content is rendered as text.
- Created/modified: `app/services/reviews.py`, `app/api/investigations.py`, `app/mcp_server.py`, `app/main.py`, `app/static/{index.html,style.css,app.js}`, `tests/{conftest.py,test_reviews_mcp.py}`, `scripts/verify_browser.py`, `requirements-dev.txt`, `.env.example`, `compose.yaml`.
- Verification: **78 tests passed in 26.87s**; JavaScript syntax check passed. Actual MCP stdio initialization/list-tools/input-validation/unauthorized-access checks passed.
- Actual headless Edge workflow passed registration/login, real OCR upload/preview, safe text rendering, investigation polling, revision, approval, rejection, history, mobile overflow check and logout, with **zero JavaScript errors**. Screenshots saved in `artifacts/`.
- Verify browser flow with `python scripts/verify_browser.py` on Windows with Edge and Playwright installed, against the running demo stack. Current dashboard: http://localhost:8010/. Next: Phase 5 hardening, CI, deployment preparation and final verification.

## Phase 5 — implemented; final local verification complete

- Added database-serialized five-investigation/user/UTC-day quota including revisions, single-process authentication rate limits, streaming request-body limits, security headers/CSP, explicit test isolation from all paid credentials, and log-context truncation disclosure. Demo approvals, including legacy records, cannot contaminate live history retrieval.
- Demo mode performs no OpenAI or Tavily calls; real mode uses actual model/embedding adapters with bounded requests, compact context, token caps, batched/deduplicated vectors and numeric usage logging. Provider budgets must still be managed in the provider account.
- Added GitHub Actions with pgvector services, migrations/schema checks, pytest, actual OCR, seeding, evaluation and uploaded test artifacts. Added a Render Docker Blueprint and Neon/TLS/secret instructions. Checked current Render free-plan and Neon pgvector/plan limits using official documentation on 29 November 2026. No remote resources were provisioned.
- Replaced README with complete architecture, workflow, RAG, OCR, source verification, historical retrieval, human review, MCP, LangSmith, API/schema, setup/configuration, Docker, testing/evaluation, deployment, security, limitations and future work.
- Created/modified: `app/core/{middleware.py,config.py}`, `app/main.py`, `app/ai/{parsing.py,reporting.py,tracing.py}`, `app/services/{knowledge.py,reviews.py,investigations.py}`, `app/static/app.js`, `tests/{conftest.py,test_security.py,test_ai.py}`, `evaluation/run_eval.py`, `scripts/verify_browser.py`, `Dockerfile`, `.env.example`, `.gitignore`, `.github/workflows/ci.yml`, `render.yaml`, `README.md`, `docs/{DEPLOYMENT.md,SECURITY.md}` and this record.

### Final executed checks

| Check | Actual result |
|---|---|
| Complete pytest suite, with paid credentials forced empty | **90 passed in 21.93s**, no warnings |
| Real Edge browser on hardened Docker app | Registration/login, real OCR preview, safe text rendering, polling, revision, approval, rejection, history, mobile overflow, logout passed; zero JavaScript errors |
| Actual Tesseract smoke test in final Docker image | Extracted **ERROR connection timeout** |
| Official MCP SDK stdio | Initialization, tool listing, input validation and unauthorized denial passed |
| Live-mode model/RAG/approval pipeline | Passed with mocked paid providers and actual pgvector/database operations |
| Enabled official LangSmith SDK with offline sink | Graph/node traces emitted; incident payload absent; metadata and redaction checks passed |
| Docker Compose build/start | Passed; migrations and idempotent seeding run before server startup |
| Final application migration state | **0002 (head)**; no schema drift |
| Fresh disposable full migration cycle | Upgrade to head, downgrade to base, re-upgrade and schema check passed |
| Docker demo lexical Recall@3 | **10/10 = 1.0**; two unmatched examples scored below 0.35 |
| CI/Render YAML and JavaScript syntax | Local checks passed; remote CI not executed |
| Live HTTP readiness/config | Database healthy; demo true, web search false, daily quota 5 |

The final Docker evaluation initially revealed that source labels seeded with Windows backslashes were compared as Linux filenames. Source-name normalization was fixed, ingestion now writes portable paths, a regression test was added, and the actual Docker evaluation was repeated successfully. The measured 1.0 score applies only to this small, closely matching **demo lexical** dataset; no paid embedding or general root-cause accuracy metric is implied.

### Remaining external verification and operational limits

- OpenAI, Tavily and LangSmith account credentials were not supplied. Their network delivery and real vector Recall@3 are unverified; integration paths and failures are locally tested with mocks/offline sinks.
- `render.yaml` and deployment documentation are ready; the project has not been pushed to a remote repository or deployed to Render/Neon. The GitHub Actions configuration has not run remotely.
- BackgroundTasks are not durable. Restarted pending/running jobs require a trusted operator's recovery after confirming no worker is active; no job queue was added.
- Auth limiting is per process and resets on restart. Tokens lack early revocation. OCR quality varies and provenance checks are not semantic faithfulness evaluation. See `docs/SECURITY.md` for the limits.
- Desktop/mobile screenshots are in ignored `artifacts/`. Synthetic browser-verification accounts/incidents remain in the local DB. Local credentials remain only in ignored `.env`.
- The application/database remain running for inspection; the isolated test database is stopped after verification. Restart tests with `docker compose -f compose.test.yaml up -d --wait`.

### Reproduce and next steps

Use the commands in `README.md` for Docker startup, tests, actual OCR, evaluation and browser verification. Configure private provider keys only when deliberately switching to live mode. No additional development phase is pending; external deployment/account checks are documented separately.

## Phase 1 — complete and verified

Verified on 29 November 2026. Stopped at Phase 1 as requested. Phases 2–5 have not begun.

### Completed functionality

- Modular FastAPI application with routes, schemas, services, models, settings, database sessions, authentication, authorization, and structured error handling.
- Invite-only registration, Argon2 password storage, normalized unique emails, JWT login, expiration and required claim validation, and basic user/admin role checks. Registration cannot assign privileged roles.
- Owner-isolated incident creation, list and detail APIs, severity and investigation-status filters, bounded pagination, validation and log-size limits.
- All six required PostgreSQL tables, UUID keys, foreign keys, indexes, state/revision constraints, JSONB report/history/metadata, and vector(1536) embeddings.
- Explicit versioned Alembic migration with pgvector extension initialization. Database readiness health endpoint.
- Non-root API container, PostgreSQL/pgvector Compose services, persisted application data, separate ephemeral test DB, configurable local ports, and private local environment configuration.
- Documentation and automated tests. No paid APIs were called.

### Files created

Application:

- `app/main.py` and package `__init__.py` files.
- `app/api/routes.py`.
- `app/schemas/api.py`.
- `app/models/entities.py`, `app/models/__init__.py`.
- `app/services/auth.py`, `app/services/incidents.py`.
- `app/db/session.py`.
- `app/core/config.py`, `app/core/security.py`, `app/core/errors.py`.

Database and infrastructure:

- `alembic.ini`, `migrations/env.py`, `migrations/script.py.mako`, `migrations/versions/0001_initial.py`.
- `Dockerfile`, `compose.yaml`, `compose.test.yaml`, `.dockerignore`.
- `requirements.txt`, `requirements-dev.txt`, `pytest.ini`, `.gitignore`, `.env.example`.
- Ignored `.env` containing generated local credentials; `.venv/` containing development dependencies.

Tests and documentation:

- `tests/conftest.py`, `tests/test_auth.py`, `tests/test_incidents.py`, `tests/test_database.py`.
- `README.md`, `PROGRESS.md`.

### Executed verification and actual results

| Check | Actual result |
|---|---|
| Final `.venv\\Scripts\\python.exe -m pytest -q` | **44 passed, 1 warning in 9.56 seconds** |
| Test database | Actual PostgreSQL 16 with pgvector, isolated on port 55432 |
| Docker image build and Compose startup | Passed; application and database running |
| Live HTTP `/api/v1/health` | HTTP 200, `{"status":"ok","database":"ok"}` |
| Live HTTP OpenAPI | IncidentAI version 0.1.0 returned |
| Live Docker API workflow | Registration, login, create, fetch and paginated list passed |
| Application `alembic current` | `0001 (head)` |
| Application `alembic check` | No new upgrade operations detected |
| Disposable migration DB fresh upgrade → base downgrade → head upgrade | All passed |
| Disposable migration DB schema comparison after re-upgrade | No new upgrade operations detected |
| JSONB and vector storage | Verified in automated database test, including 1536 dimensions |

The 44 cases cover registration and invitation guards, duplicate emails, password hashing, invalid logins, missing/malformed JWTs, expired/wrong-key/wrong-audience/wrong-issuer/missing-expiry tokens, unknown users and invalid subjects, role authorization, secret-safe validation, incident creation/ownership, pagination/filtering, invalid requests, unauthorized creation, database health failures, database constraints, JSONB and vector storage.

Initial verification exposed occupied host ports 5432 and 8000. Compose now supports `POSTGRES_PORT` and `API_PORT`; local `.env` selects **55433** and **8010**. Existing applications on those ports were left running. Initial localhost database connections were slow; the final test URL uses `127.0.0.1` and a five-second connect timeout. Two earlier diagnostic runs also eventually passed all 44 tests; the final result above uses the corrected configuration.

Verified runtime versions: FastAPI 0.165.0, Uvicorn 0.55.0, SQLAlchemy 2.0.58, Psycopg 3.3.9, Alembic 1.20.1, pgvector Python package 0.5.1, pydantic-settings 2.16.3, Pydantic 2.14.4, pwdlib 0.4.2, PyJWT 2.15.1. Dependencies currently use bounded version ranges.

### Known issues and limits

- One upstream Starlette deprecation warning concerns the requested HTTPX TestClient integration; all tests pass. Alembic's separate configuration deprecation warning was fixed.
- AI workflows, ingestion, review operations, OCR, web search, MCP, dashboard, and deployment are deliberately reserved for later phases. Corresponding storage tables exist now.
- Public deployment needs authentication abuse controls, HTTPS, and ingress request-size limits in the later hardening phase. Tokens expire but do not support early revocation yet.
- The private invite code and DB/JWT secrets are available only in local ignored `.env`. Do not commit or publish them.
- The application remains running for inspection. A synthetic smoke-test account and incident remain in the local app database. Tests use rollback isolation and a separate test database.

### How to verify

1. Open **http://localhost:8010/docs** and **http://localhost:8010/api/v1/health** for the currently running stack.
2. Read the private invite code from `.env`, register through Swagger, log in, and authorize using the returned bearer token.
3. Create and list incidents; a second account must receive 404 for the first account's incident ID.
4. Start/restart with `docker compose up --build -d`. Migrations apply before the API starts.
5. Run `docker compose -f compose.test.yaml up -d --wait`, then `.venv\\Scripts\\python.exe -m pytest -q`.
6. Run `docker compose exec -T api alembic current` and `docker compose exec -T api alembic check`.

### Next phase

Await **Continue to Phase 2**. Build the single LangGraph investigation workflow, custom RAG and runbook ingestion, approved-history retrieval support, optional privacy-conscious LangSmith tracing, and actual retrieval evaluation. Preserve the verified Phase 1 modules.
