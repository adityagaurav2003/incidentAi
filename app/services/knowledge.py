"""Shared RAG service. Public runbooks and owner-scoped approved history only."""
import hashlib
import re
import unicodedata
from pathlib import Path
from uuid import UUID

from langchain_openai import OpenAIEmbeddings
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import DocumentChunk, Investigation, KnowledgeDocument


def normalize(text: str) -> str:
    return re.sub(r'[ \t]+', ' ', unicodedata.normalize('NFKC', text).replace('\r\n', '\n')).strip()


def chunks(text: str, size: int = 1200, overlap: int = 180) -> list[str]:
    if size <= overlap or overlap < 0:
        raise ValueError('Chunk size must exceed a nonnegative overlap')
    text = normalize(text)
    return [text[i:i + size] for i in range(0, len(text), size - overlap) if text[i:i + size].strip()]


def embeddings() -> OpenAIEmbeddings:
    s = get_settings()
    if not s.openai_api_key.get_secret_value():
        raise ValueError('OpenAI API key is required in live mode')
    return OpenAIEmbeddings(model=s.embedding_model, api_key=s.openai_api_key.get_secret_value(), dimensions=1536, chunk_size=32, max_retries=1, request_timeout=s.llm_timeout_seconds)


def ingest(db: Session, title: str, source: str, content: str, owner_id: UUID | None = None, incident_id: UUID | None = None) -> KnowledgeDocument:
    content = normalize(content)
    if not content:
        raise ValueError('Document is empty')
    # Owner is part of the hash: private histories cannot collide across tenants.
    namespace = f'{owner_id}:{incident_id}' if owner_id else str(owner_id)
    digest = hashlib.sha256(f'{namespace}:{content}'.encode()).hexdigest()
    existing = db.scalar(select(KnowledgeDocument).where(KnowledgeDocument.content_hash == digest))
    if existing:
        # A demo seed may later be upgraded to real vectors without duplicating text.
        missing = db.scalars(select(DocumentChunk).where(DocumentChunk.document_id == existing.id, DocumentChunk.embedding.is_(None))).all()
        if missing and not get_settings().demo_mode:
            for chunk, vector in zip(missing, embeddings().embed_documents([c.content for c in missing]), strict=True):
                chunk.embedding = vector
        return existing
    texts = chunks(content)
    vectors = [None] * len(texts) if get_settings().demo_mode else embeddings().embed_documents(texts)
    document = KnowledgeDocument(title=title, source=source, content_hash=digest, owner_id=owner_id, incident_id=incident_id)
    db.add(document)
    db.flush()
    for i, (text, vector) in enumerate(zip(texts, vectors, strict=True)):
        db.add(DocumentChunk(document_id=document.id, content=text, embedding=vector, chunk_metadata={'position': i, 'kind': 'history' if owner_id else 'runbook', 'embedding_model': None if vector is None else get_settings().embedding_model}))
    db.flush()
    return document


def ingest_file(db: Session, path: Path) -> KnowledgeDocument:
    if path.suffix.lower() not in {'.md', '.txt'} or path.stat().st_size > 2_000_000:
        raise ValueError('Use Markdown/TXT documents up to 2 MB')
    return ingest(db, path.stem.replace('_', ' ').title(), path.as_posix(), path.read_text(encoding='utf-8'))


def retrieve(db: Session, query: str, owner_id: UUID, k: int | None = None, runbooks_only: bool = False) -> list[dict]:
    s = get_settings()
    k = min(k or s.rag_top_k, 5)
    if k < 1:
        raise ValueError('k must be between 1 and 5')
    visibility = KnowledgeDocument.owner_id.is_(None) if runbooks_only else or_(KnowledgeDocument.owner_id.is_(None), KnowledgeDocument.owner_id == owner_id)
    # Recheck approval at retrieval time as a defense against stale indexed history.
    approved_history = select(Investigation.id).where(Investigation.incident_id == KnowledgeDocument.incident_id, Investigation.status == 'approved')
    if not s.demo_mode:
        approved_history = approved_history.where(Investigation.report['mode'].astext == 'live')
    approved = or_(KnowledgeDocument.incident_id.is_(None), approved_history.exists())
    statement = select(DocumentChunk, KnowledgeDocument).join(KnowledgeDocument).where(visibility, approved)
    if not s.demo_mode:
        statement = statement.where(~KnowledgeDocument.source.like('demo-incident:%'))
    if s.demo_mode:
        terms = set(re.findall(r'[a-z0-9]+', query.lower()))
        scored = []
        for chunk, document in db.execute(statement):
            words = set(re.findall(r'[a-z0-9]+', chunk.content.lower()))
            score = len(terms & words) / max(1, len(terms))
            if score:
                scored.append((score, chunk, document))
        rows = sorted(scored, key=lambda x: x[0], reverse=True)[:k]
    else:
        vector = embeddings().embed_query(query[:2000])
        distance = DocumentChunk.embedding.cosine_distance(vector)
        result = db.execute(statement.add_columns(distance.label('distance')).where(DocumentChunk.embedding.is_not(None)).order_by(distance).limit(k))
        rows = [(max(0.0, 1 - float(d)), c, doc) for c, doc, d in result]
    return [{'title': d.title, 'document_id': str(d.id), 'chunk_id': str(c.id), 'excerpt': c.content, 'score': score} for score, c, d in rows]
