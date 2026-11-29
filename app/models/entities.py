import uuid
from datetime import datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text, Uuid, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base


class CreatedAt:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class User(CreatedAt, Base):
    __tablename__ = 'users'
    __table_args__ = (CheckConstraint("role IN ('user', 'admin')", name='ck_users_role'),)
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20), default='user', server_default='user')


class Incident(CreatedAt, Base):
    __tablename__ = 'incidents'
    __table_args__ = (
        CheckConstraint("severity IN ('low', 'medium', 'high', 'critical')", name='ck_incidents_severity'),
        CheckConstraint('length(logs) BETWEEN 1 AND 100000', name='ck_incidents_logs'),
        Index('ix_incidents_owner_created', 'owner_id', 'created_at'),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'))
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default='')
    service: Mapped[str] = mapped_column(String(100))
    severity: Mapped[str] = mapped_column(String(20))
    logs: Mapped[str] = mapped_column(Text)


class Investigation(CreatedAt, Base):
    __tablename__ = 'investigations'
    __table_args__ = (
        CheckConstraint("status IN ('pending','running','awaiting_review','approved','rejected','failed')", name='ck_investigations_status'),
        CheckConstraint('revision_count BETWEEN 0 AND 2', name='ck_investigations_revisions'),
        Index('ix_investigations_incident_status', 'incident_id', 'status'),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    incident_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('incidents.id', ondelete='CASCADE'))
    status: Mapped[str] = mapped_column(String(30), default='pending', server_default='pending')
    report: Mapped[dict | None] = mapped_column(JSONB)
    status_history: Mapped[list] = mapped_column(JSONB, default=list, server_default='[]')
    revision_count: Mapped[int] = mapped_column(Integer, default=0, server_default='0')
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class ReviewDecision(CreatedAt, Base):
    __tablename__ = 'review_decisions'
    __table_args__ = (CheckConstraint("decision IN ('approve','reject','request_revision')", name='ck_review_decision'),)
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    investigation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('investigations.id', ondelete='CASCADE'), index=True)
    reviewer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))
    decision: Mapped[str] = mapped_column(String(30))
    notes: Mapped[str] = mapped_column(Text, default='')


class KnowledgeDocument(CreatedAt, Base):
    __tablename__ = 'knowledge_documents'
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    title: Mapped[str] = mapped_column(String(200))
    source: Mapped[str] = mapped_column(Text)
    content_hash: Mapped[str] = mapped_column(String(64), unique=True)
    owner_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), index=True)
    incident_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('incidents.id', ondelete='CASCADE'))


class DocumentChunk(Base):
    __tablename__ = 'document_chunks'
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('knowledge_documents.id', ondelete='CASCADE'), index=True)
    content: Mapped[str] = mapped_column(Text)
    embedding: Mapped[list[float] | None] = mapped_column(Vector(1536))
    # SQLAlchemy reserves the Python attribute `metadata`.
    chunk_metadata: Mapped[dict] = mapped_column('metadata', JSONB, default=dict, server_default='{}')
