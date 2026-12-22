"""RAG service over runbooks and indexed investigation history."""

import hashlib
import json
import re
import unicodedata
from pathlib import Path
from uuid import UUID

from langchain_openai import OpenAIEmbeddings
from sqlalchemy import String, cast, or_, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import DocumentChunk, Investigation, KnowledgeDocument


def normalize(text: str) -> str:
    return re.sub(r'[ \t]+', ' ', unicodedata.normalize('NFKC', text).replace('\r\n', '\n')).strip()


def chunks(text: str, size: int = 1200, overlap: int = 180) -> list[str]:
    if size <= overlap or overlap < 0:
        raise ValueError('Chunk size must exceed a nonnegative overlap')
    text = normalize(text)
    return [text[i : i + size] for i in range(0, len(text), size - overlap) if text[i : i + size].strip()]


def history_namespace(incident_id: UUID, source: str) -> str:
    return f'{incident_id}:{source}'


def embeddings() -> OpenAIEmbeddings:
    s = get_settings()
    if not s.openai_api_key.get_secret_value():
        raise ValueError('OpenAI API key is required in live mode')
    return OpenAIEmbeddings(
        model=s.embedding_model,
        api_key=s.openai_api_key.get_secret_value(),
        dimensions=1536,
        chunk_size=32,
        max_retries=1,
        request_timeout=s.llm_timeout_seconds,
    )


def ingest(db: Session, title: str, source: str, content: str, incident_id: UUID | None = None) -> KnowledgeDocument:
    content = normalize(content)
    if not content:
        raise ValueError('Document is empty')
    # Runbooks dedupe by content alone ('None' keeps hashes of already-seeded runbooks);
    # history is namespaced by incident and source so identical reports stay separate.
    namespace = history_namespace(incident_id, source) if incident_id else 'None'
    digest = hashlib.sha256(f'{namespace}:{content}'.encode()).hexdigest()
    existing = db.scalar(select(KnowledgeDocument).where(KnowledgeDocument.content_hash == digest))
    if existing:
        # Fill missing vectors without duplicating text.
        missing = db.scalars(
            select(DocumentChunk).where(DocumentChunk.document_id == existing.id, DocumentChunk.embedding.is_(None))
        ).all()
        if missing:
            for chunk, vector in zip(missing, embeddings().embed_documents([c.content for c in missing]), strict=True):
                chunk.embedding = vector
        return existing
    texts = chunks(content)
    vectors = embeddings().embed_documents(texts)
    document = KnowledgeDocument(title=title, source=source, content_hash=digest, incident_id=incident_id)
    db.add(document)
    db.flush()
    for i, (text, vector) in enumerate(zip(texts, vectors, strict=True)):
        db.add(
            DocumentChunk(
                document_id=document.id,
                content=text,
                embedding=vector,
                chunk_metadata={
                    'position': i,
                    'kind': 'history' if incident_id else 'runbook',
                    'embedding_model': None if vector is None else get_settings().embedding_model,
                },
            )
        )
    db.flush()
    return document


def ingest_file(db: Session, path: Path) -> KnowledgeDocument:
    if path.suffix.lower() not in {'.md', '.txt'} or path.stat().st_size > 2_000_000:
        raise ValueError('Use Markdown/TXT documents up to 2 MB')
    return ingest(db, path.stem.replace('_', ' ').title(), path.as_posix(), path.read_text(encoding='utf-8'))


def retrieve(db: Session, query: str, k: int | None = None, runbooks_only: bool = False) -> list[dict]:
    s = get_settings()
    k = min(k or s.rag_top_k, 5)
    if k < 1:
        raise ValueError('k must be between 1 and 5')
    usable_history = select(Investigation.id).where(
        Investigation.incident_id == KnowledgeDocument.incident_id,
        Investigation.status.in_(['awaiting_review', 'approved']),
        Investigation.report['mode'].astext == 'live',
        KnowledgeDocument.source
        == ('incident:' + cast(Investigation.incident_id, String) + ':investigation:' + cast(Investigation.id, String)),
    )
    usable = (
        KnowledgeDocument.incident_id.is_(None)
        if runbooks_only
        else or_(KnowledgeDocument.incident_id.is_(None), usable_history.exists())
    )
    statement = (
        select(DocumentChunk, KnowledgeDocument)
        .join(KnowledgeDocument)
        .where(usable, ~KnowledgeDocument.source.like('demo-incident:%'))
    )
    vector = embeddings().embed_query(query[:2000])
    distance = DocumentChunk.embedding.cosine_distance(vector)
    result = db.execute(
        statement.add_columns(distance.label('distance'))
        .where(DocumentChunk.embedding.is_not(None))
        .order_by(distance)
        .limit(k)
    )
    rows = [(max(0.0, 1 - float(d)), c, doc) for c, doc, d in result]
    return [
        {
            'title': d.title,
            'document_id': str(d.id),
            'chunk_id': str(c.id),
            'excerpt': c.content,
            'score': score,
            'kind': 'history' if d.incident_id else 'runbook',
        }
        for score, c, d in rows
    ]


def index_investigation(db, incident, investigation):
    """Replace this investigation's index on revision; reports remain human-reviewable."""
    source = f'incident:{incident.id}:investigation:{investigation.id}'
    content = f'Investigation for {incident.service}: {incident.title}\nLogs: {incident.logs[:4000]}\n' + json.dumps(
        investigation.report, ensure_ascii=False
    )
    namespace = history_namespace(incident.id, source)
    digest = hashlib.sha256(f'{namespace}:{normalize(content)}'.encode()).hexdigest()
    existing = db.scalar(select(KnowledgeDocument).where(KnowledgeDocument.source == source))
    if existing and existing.content_hash == digest:
        return existing
    if existing:
        db.delete(existing)
        db.flush()
    return ingest(db, incident.title, source, content, incident.id)
