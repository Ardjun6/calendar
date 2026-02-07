"""Add discord_id to users table

Revision ID: 005
Revises: 004
"""
from alembic import op
import sqlalchemy as sa

revision = '005'
down_revision = '004'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('users', sa.Column('discord_id', sa.String(30), nullable=True))
    op.create_unique_constraint('uq_users_discord_id', 'users', ['discord_id'])
    op.create_index('idx_users_discord_id', 'users', ['discord_id'])


def downgrade():
    op.drop_index('idx_users_discord_id', table_name='users')
    op.drop_constraint('uq_users_discord_id', 'users', type_='unique')
    op.drop_column('users', 'discord_id')
