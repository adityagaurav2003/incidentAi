"""Remove the placeholder users table and every owner/reviewer reference.

IncidentAI is a single shared workspace with no accounts. Runbooks are now
identified by having no incident (incident_id IS NULL) instead of no owner.
"""

import sqlalchemy as sa
from alembic import op

revision = '0004'
down_revision = '0003'
branch_labels = depends_on = None

WORKSPACE_USER_ID = '00000000-0000-4000-8000-000000000001'


def upgrade():
    # Dropping a column also drops its foreign keys and indexes in PostgreSQL.
    op.drop_index('ix_incidents_owner_created', 'incidents')
    op.drop_column('incidents', 'owner_id')
    op.create_index('ix_incidents_created', 'incidents', ['created_at'])
    op.drop_column('review_decisions', 'reviewer_id')
    op.drop_index('ix_knowledge_documents_owner_id', 'knowledge_documents')
    op.drop_column('knowledge_documents', 'owner_id')
    op.drop_table('users')


def downgrade():
    # Everything is restored as owned by the former shared workspace user.
    op.create_table(
        'users',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.execute(f"INSERT INTO users (id) VALUES ('{WORKSPACE_USER_ID}')")
    op.add_column('knowledge_documents', sa.Column('owner_id', sa.Uuid(), nullable=True))
    op.execute(f"UPDATE knowledge_documents SET owner_id = '{WORKSPACE_USER_ID}' WHERE incident_id IS NOT NULL")
    op.create_foreign_key(
        'fk_knowledge_owner', 'knowledge_documents', 'users', ['owner_id'], ['id'], ondelete='CASCADE'
    )
    op.create_index('ix_knowledge_documents_owner_id', 'knowledge_documents', ['owner_id'])
    op.add_column('review_decisions', sa.Column('reviewer_id', sa.Uuid(), nullable=True))
    op.execute(f"UPDATE review_decisions SET reviewer_id = '{WORKSPACE_USER_ID}'")
    op.alter_column('review_decisions', 'reviewer_id', nullable=False)
    op.create_foreign_key(None, 'review_decisions', 'users', ['reviewer_id'], ['id'])
    op.drop_index('ix_incidents_created', 'incidents')
    op.add_column('incidents', sa.Column('owner_id', sa.Uuid(), nullable=True))
    op.execute(f"UPDATE incidents SET owner_id = '{WORKSPACE_USER_ID}'")
    op.alter_column('incidents', 'owner_id', nullable=False)
    op.create_foreign_key(None, 'incidents', 'users', ['owner_id'], ['id'], ondelete='CASCADE')
    op.create_index('ix_incidents_owner_created', 'incidents', ['owner_id', 'created_at'])
