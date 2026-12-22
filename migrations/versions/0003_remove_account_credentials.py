"""Remove unused login credentials; preserve owner IDs and all incident records."""

import sqlalchemy as sa
from alembic import op

revision = '0003'
down_revision = '0002'
branch_labels = depends_on = None


def upgrade():
    op.drop_constraint('ck_users_role', 'users', type_='check')
    op.drop_column('users', 'email')
    op.drop_column('users', 'password_hash')
    op.drop_column('users', 'role')


def downgrade():
    # Credentials are deliberately not restored; these are non-login placeholders.
    op.add_column('users', sa.Column('email', sa.String(254), nullable=True))
    op.add_column('users', sa.Column('password_hash', sa.String(255), nullable=False, server_default='removed'))
    op.add_column('users', sa.Column('role', sa.String(20), nullable=False, server_default='user'))
    op.execute("UPDATE users SET email = id::text || '@removed.invalid'")
    op.alter_column('users', 'email', nullable=False)
    op.create_unique_constraint('users_email_key', 'users', ['email'])
    op.create_check_constraint('ck_users_role', 'users', "role IN ('user', 'admin')")
