"""Scope historical knowledge to its incident owner."""

import sqlalchemy as sa
from alembic import op

revision = '0002'
down_revision = '0001'
branch_labels = depends_on = None


def upgrade():
    op.add_column('knowledge_documents', sa.Column('owner_id', sa.Uuid(), nullable=True))
    op.add_column('knowledge_documents', sa.Column('incident_id', sa.Uuid(), nullable=True))
    op.create_foreign_key(
        'fk_knowledge_owner', 'knowledge_documents', 'users', ['owner_id'], ['id'], ondelete='CASCADE'
    )
    op.create_foreign_key(
        'fk_knowledge_incident', 'knowledge_documents', 'incidents', ['incident_id'], ['id'], ondelete='CASCADE'
    )
    op.create_index('ix_knowledge_documents_owner_id', 'knowledge_documents', ['owner_id'])


def downgrade():
    op.drop_index('ix_knowledge_documents_owner_id', 'knowledge_documents')
    op.drop_constraint('fk_knowledge_incident', 'knowledge_documents', type_='foreignkey')
    op.drop_constraint('fk_knowledge_owner', 'knowledge_documents', type_='foreignkey')
    op.drop_column('knowledge_documents', 'incident_id')
    op.drop_column('knowledge_documents', 'owner_id')
