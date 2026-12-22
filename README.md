# IncidentAI

IncidentAI is an AI-powered incident investigation platform that analyzes application logs, retrieves relevant technical documentation, and generates evidence-backed root cause reports with suggested remediation steps.

## Demo

![Incident desk](docs/images/dashboard.png)

A live run on realistic `orders-api` logs (connection-pool exhaustion, Postgres timeouts, HTTP 503). Full output: [docs/example_report.json](docs/example_report.json).

![Investigation report](docs/images/report.png)

| Report field | Result of the live run |
| --- | --- |
| Confidence | **medium**: errors are explicit, but database server metrics are missing |
| Verified observations | 4 exact log lines, each checked against the submitted logs |
| Top hypothesis | Connection-pool saturation from connections left *idle in transaction* (18 seen, oldest 412 s) |
| Evidence | A previous indexed `orders-api` timeout investigation (RAG over incident history) |
| Next steps | 6 diagnostic actions and 5 remediation steps for human review; nothing is executed |

## Features

- Log analysis and screenshot-to-text extraction using local Tesseract OCR.
- RAG-based retrieval from internal runbooks and historical investigations using pgvector.
- Conditional retrieval retries and official documentation search when internal evidence is insufficient.
- Structured reports containing observations, root cause hypotheses, citations and remediation steps.
- Human-in-the-loop approval, rejection and revision of investigation reports.
- LangSmith tracing, token tracking and retrieval evaluation (Recall@1/3, MRR and negative rejection).
- Database locking, duplicate investigation prevention and automatic recovery of investigations interrupted by a restart.

## System Design

```mermaid
flowchart TD
    U[User] --> UI[Web Dashboard]
    UI --> API[FastAPI Backend]
    API --> OCR[Local Tesseract OCR]
    OCR --> API
    API --> BG[Background Investigation]
    BG --> LG[LangGraph Workflow]
    LG --> R[Retrieval Service]
    R --> DB[(PostgreSQL + pgvector)]
    R --> E[OpenAI Embeddings]
    LG --> LLM[OpenAI LLM]
    LG --> W[Official Documentation Search]
    LG -. Tracing .-> LS[LangSmith]
    LG --> DB
    API <--> DB
```

## Investigation Workflow

```mermaid
flowchart TD
    A[Paste logs or upload screenshot] --> B[Extract and analyze logs]
    B --> C[Retrieve internal evidence]
    C --> D{Evidence sufficient?}
    D -->|Yes| G[Generate investigation report]
    D -->|No| E[Retry retrieval once]
    E --> F{Still insufficient and search allowed?}
    F -->|Yes| W[Search official documentation]
    F -->|No| G
    W --> G
    G --> H[Validate citation provenance]
    H --> I[Save and index report]
    I --> J[Human review]
    J -->|Approve| K[Mark reviewed]
    J -->|Reject| L[Exclude from retrieval]
    J -->|Revise| B
```

The workflow searches internal knowledge first and uses external search only when necessary and enabled. Reports distinguish observed errors from possible root causes. Remediation commands are never executed automatically.

## Tech Stack

| Component | Technology |
| --- | --- |
| Backend | Python, FastAPI, Pydantic |
| AI | LangGraph, LangChain, OpenAI |
| Database | PostgreSQL, pgvector, SQLAlchemy, Alembic |
| OCR | Tesseract, Pillow |
| Frontend | HTML, CSS, JavaScript |
| Testing and infrastructure | pytest, Docker, GitHub Actions |
| Observability | LangSmith |

## Run Locally

Prerequisites: Docker Desktop and an OpenAI API key.

1. Clone the repository.

   ```bash
   git clone https://github.com/adityagaurav2003/incidentAi.git
   cd incidentAi
   ```

2. Copy `.env.example` to `.env` and configure the following values:

   ```env
   OPENAI_API_KEY=your-api-key
   POSTGRES_PASSWORD=your-local-password
   CHAT_MODEL=gpt-4.1-mini
   WEB_SEARCH_ENABLED=true
   ```

   Keep the remaining settings from `.env.example`. Configure `LANGSMITH_API_KEY` if tracing is required.

3. Start the application.

   ```bash
   docker compose up --build -d
   ```

4. Open [http://localhost:8010](http://localhost:8010).

Database migrations and ten sample runbooks are initialized automatically. Initial embedding generation and live investigations incur OpenAI API charges.

## Testing and Evaluation

With Python 3.12 installed:

```bash
pip install -r requirements-dev.txt
docker compose -f compose.test.yaml up -d --wait
python -m pytest -q
```

Run retrieval evaluation after application startup:

```bash
docker compose exec -T api python evaluation/run_eval.py
```

Tests mock paid AI providers. Retrieval evaluation (`python evaluation/run_eval.py`) uses live embeddings over 31 labeled queries (direct, realistic log lines and paraphrases) and 6 queries with no matching runbook. It reports Recall@1/3 and MRR per query style, plus how often unrelated queries correctly stay below the relevance threshold. It measures retrieval, not root cause accuracy.

Latest run (`text-embedding-3-small`, threshold 0.35, [evaluation/results.json](evaluation/results.json)):

| Query style | Examples | Recall@1 | Recall@3 | MRR |
| --- | --- | --- | --- | --- |
| Direct (runbook wording) | 10 | 1.00 | 1.00 | 1.00 |
| Realistic log lines | 11 | 1.00 | 1.00 | 1.00 |
| Paraphrased descriptions | 10 | 0.60 | 1.00 | 0.80 |
| **All labeled** | **31** | **0.87** | **1.00** | **0.94** |

Negative rejection: **6/6** queries with no matching runbook (e.g. TLS certificate errors, DNS `ENOTFOUND`, disk full) scored below the threshold (max 0.28), so the workflow correctly treats internal evidence as insufficient and falls back to official documentation search.

Paraphrased descriptions are the weak spot: the right runbook is always in the top 3 but ranks first only 60% of the time. With 10 runbooks, Recall@3 is an easy bar; the dataset is meant to grow with the knowledge base.

## Current Limitations

- The application uses a shared workspace without authentication.
- Background investigations do not survive server restarts; interrupted ones are marked failed automatically.
- Reports are indexed before human approval; citation validation checks provenance, not semantic correctness.

## Data and Security

- One shared workspace with no accounts; anyone with access can create, review and delete incidents.
- OpenAI receives bounded log context (first 8,000 characters) and retrieved evidence. Web search receives only error identifiers such as `SSLCertVerificationError`, never raw logs, hostnames or credentials, and is restricted to official documentation sites.
- Rejected reports are excluded from retrieval. Deleting an incident cascades to its investigations, reviews and indexed history.
- Screenshots are validated (type, size, dimensions), OCR has a timeout, and images are not stored. Request size limits and security headers are always on. Remediation commands are never executed.
- LangSmith traces hide inputs and outputs; only IDs and numeric metrics are kept.
- There is no usage limit: set a spending limit on the OpenAI account.

## Deploying to Render

1. Create a persistent PostgreSQL database with pgvector (for example Neon) and use its URL as `postgresql+psycopg://...?sslmode=require`.
2. Create a Render Blueprint from `render.yaml` and set `DATABASE_URL` and `OPENAI_API_KEY` (optionally `LANGSMITH_API_KEY`) as secrets.
3. Deploy, then check `/api/v1/health`. Startup applies migrations and seeds the runbooks.

Free hosting may idle or restart; interrupted investigations are marked failed automatically. If LangSmith uploads return 403, check `LANGSMITH_WORKSPACE_ID` and that `LANGSMITH_ENDPOINT` matches your account region (US, EU or APAC).
