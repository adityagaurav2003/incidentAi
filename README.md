# IncidentAI

IncidentAI is an AI-powered incident investigation platform that analyzes application logs, retrieves relevant technical documentation, and generates evidence-backed root cause reports with suggested remediation steps.

## Features

- Log analysis and screenshot-to-text extraction using local Tesseract OCR.
- RAG-based retrieval from internal runbooks and historical investigations using pgvector.
- Conditional retrieval retries and official documentation search when internal evidence is insufficient.
- Structured reports containing observations, root cause hypotheses, citations and remediation steps.
- Human-in-the-loop approval, rejection and revision of investigation reports.
- LangSmith tracing, token tracking and Recall@3 retrieval evaluation.
- Daily usage limits, database locking and duplicate investigation prevention.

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

Tests mock paid AI providers. Retrieval evaluation uses live embeddings and measures Recall@3, not root cause accuracy.

## Current Limitations

- The application uses a shared workspace without authentication.
- Background investigations do not survive server restarts.
- Reports are indexed before human approval; citation validation checks provenance, not semantic correctness.

Deployment instructions: [Render deployment](docs/DEPLOYMENT.md).
