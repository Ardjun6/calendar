"""Add sharing, categories, and user preferences tables

Revision ID: 002_phase3_features
Revises: 001_initial
Create Date: 2026-02-03

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers
revision = '002_phase3_features'
down_revision = '001_initial'
branch_labels = None
depends_on = None


def upgrade():
    # Create categories table
    op.create_table(
        'categories',
        sa.Column('id', postgresql.UUID(as_uuid=False), nullable=False),
        sa.Column('owner_id', sa.String(64), nullable=False),
        sa.Column('name', sa.String(100), nullable=False),
        sa.Column('color', sa.String(7), nullable=False, default='#3788d8'),
        sa.Column('emoji', sa.String(10), nullable=False, default='📅'),
        sa.Column('auto_rules', postgresql.JSON(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('owner_id', 'name', name='uq_owner_category_name')
    )
    op.create_index('idx_category_owner', 'categories', ['owner_id'])

    # Create calendar_shares table
    op.create_table(
        'calendar_shares',
        sa.Column('id', postgresql.UUID(as_uuid=False), nullable=False),
        sa.Column('calendar_id', postgresql.UUID(as_uuid=False), nullable=False),
        sa.Column('user_id', sa.String(64), nullable=False),
        sa.Column('permission', sa.String(20), nullable=False, default='view'),
        sa.Column('invited_by', sa.String(64), nullable=False),
        sa.Column('accepted', sa.Boolean(), nullable=False, default=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['calendar_id'], ['calendars.id'], ondelete='CASCADE'),
        sa.UniqueConstraint('calendar_id', 'user_id', name='uq_calendar_user_share')
    )
    op.create_index('idx_share_calendar', 'calendar_shares', ['calendar_id'])
    op.create_index('idx_share_user', 'calendar_shares', ['user_id'])

    # Create user_preferences table
    op.create_table(
        'user_preferences',
        sa.Column('user_id', sa.String(64), nullable=False),
        sa.Column('timezone', sa.String(64), nullable=False, default='Europe/Amsterdam'),
        sa.Column('daily_digest_enabled', sa.Boolean(), nullable=False, default=False),
        sa.Column('daily_digest_time', sa.String(5), nullable=False, default='08:00'),
        sa.Column('weekly_digest_enabled', sa.Boolean(), nullable=False, default=False),
        sa.Column('weekly_digest_day', sa.Integer(), nullable=False, default=0),
        sa.Column('default_reminder_minutes', sa.Integer(), nullable=False, default=15),
        sa.Column('show_weekends', sa.Boolean(), nullable=False, default=True),
        sa.Column('week_starts_on', sa.Integer(), nullable=False, default=0),
        sa.Column('time_format', sa.String(10), nullable=False, default='24h'),
        sa.Column('dm_notifications', sa.Boolean(), nullable=False, default=True),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('user_id')
    )

    # Add category_id to events table
    op.add_column(
        'events',
        sa.Column('category_id', postgresql.UUID(as_uuid=False), nullable=True)
    )
    op.create_foreign_key(
        'fk_event_category',
        'events', 'categories',
        ['category_id'], ['id'],
        ondelete='SET NULL'
    )
    op.create_index('idx_event_category', 'events', ['category_id'])


def downgrade():
    # Remove category_id from events
    op.drop_index('idx_event_category', 'events')
    op.drop_constraint('fk_event_category', 'events', type_='foreignkey')
    op.drop_column('events', 'category_id')

    # Drop tables
    op.drop_table('user_preferences')
    op.drop_table('calendar_shares')
    op.drop_table('categories')
