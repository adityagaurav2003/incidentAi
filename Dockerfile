FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
ENV EVAL_OUTPUT=/tmp/incidentai-evaluation.json
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr fonts-dejavu-core && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app app
COPY migrations migrations
COPY alembic.ini .
COPY scripts scripts
COPY sample_docs sample_docs
COPY evaluation evaluation
RUN useradd --create-home incidentai
USER incidentai
EXPOSE 8000
CMD ["sh", "-c", "alembic upgrade head && python scripts/seed_runbooks.py && exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
