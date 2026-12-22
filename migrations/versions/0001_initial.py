"""Phase 1 foundation, including pgvector (1536-dimensional embeddings)."""

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

revision = '0001'
down_revision = None
branch_labels = None
depends_on = None


def created_at():
    return sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)


def upgrade():
    op.execute('CREATE EXTENSION IF NOT EXISTS vector')
    op.create_table(
        'users',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('email', sa.String(254), nullable=False, unique=True),
        sa.Column('password_hash', sa.String(255), nullable=False),
        sa.Column('role', sa.String(20), server_default='user', nullable=False),
        created_at(),
        sa.CheckConstraint("role IN ('user', 'admin')", name='ck_users_role'),
    )
    op.create_table(
        'incidents',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('owner_id', sa.Uuid(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('title', sa.String(200), nullable=False),
        sa.Column('description', sa.Text(), nullable=False),
        sa.Column('service', sa.String(100), nullable=False),
        sa.Column('severity', sa.String(20), nullable=False),
        sa.Column('logs', sa.Text(), nullable=False),
        created_at(),
        sa.CheckConstraint("severity IN ('low', 'medium', 'high', 'critical')", name='ck_incidents_severity'),
        sa.CheckConstraint('length(logs) BETWEEN 1 AND 100000', name='ck_incidents_logs'),
    )
    op.create_index('ix_incidents_owner_created', 'incidents', ['owner_id', 'created_at'])
    op.create_table(
        'investigations',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('incident_id', sa.Uuid(), sa.ForeignKey('incidents.id', ondelete='CASCADE'), nullable=False),
        sa.Column('status', sa.String(30), server_default='pending', nullable=False),
        sa.Column('report', postgresql.JSONB(), nullable=True),
        sa.Column('status_history', postgresql.JSONB(), server_default='[]', nullable=False),
        sa.Column('revision_count', sa.Integer(), server_default='0', nullable=False),
        created_at(),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "status IN ('pending','running','awaiting_review','approved','rejected','failed')",
            name='ck_investigations_status',
        ),
        sa.CheckConstraint('revision_count BETWEEN 0 AND 2', name='ck_investigations_revisions'),
    )
    op.create_index('ix_investigations_incident_status', 'investigations', ['incident_id', 'status'])
    op.create_table(
        'review_decisions',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column(
            'investigation_id', sa.Uuid(), sa.ForeignKey('investigations.id', ondelete='CASCADE'), nullable=False
        ),
        sa.Column('reviewer_id', sa.Uuid(), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('decision', sa.String(30), nullable=False),
        sa.Column('notes', sa.Text(), nullable=False),
        created_at(),
        sa.CheckConstraint("decision IN ('approve','reject','request_revision')", name='ck_review_decision'),
    )
    op.create_index('ix_review_decisions_investigation_id', 'review_decisions', ['investigation_id'])
    op.create_table(
        'knowledge_documents',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('title', sa.String(200), nullable=False),
        sa.Column('source', sa.Text(), nullable=False),
        sa.Column('content_hash', sa.String(64), nullable=False, unique=True),
        created_at(),
    )
    op.create_table(
        'document_chunks',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column(
            'document_id', sa.Uuid(), sa.ForeignKey('knowledge_documents.id', ondelete='CASCADE'), nullable=False
        ),
        sa.Column('content', sa.Text(), nullable=False),
        sa.Column('embedding', Vector(1536), nullable=True),
        sa.Column('metadata', postgresql.JSONB(), server_default='{}', nullable=False),
    )
    op.create_index('ix_document_chunks_document_id', 'document_chunks', ['document_id'])


def downgrade():
    for table in ['document_chunks', 'knowledge_documents', 'review_decisions', 'investigations', 'incidents', 'users']:
        op.drop_table(table)
    # Leave the extension installed: other applications may share this database.
