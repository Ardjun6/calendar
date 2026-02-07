"""Initial migration - create all tables

Revision ID: 001_initial
Revises:
Create Date: 2026-01-31

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers
revision = '001_initial'
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    # Create calendars table
    op.create_table(
        'calendars',
        sa.Column('id', postgresql.UUID(as_uuid=False), nullable=False),
        sa.Column('name', sa.String(255), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('color', sa.String(7), nullable=False, default='#3788d8'),
        sa.Column('owner_id', sa.String(64), nullable=False),
        sa.Column('is_default', sa.Boolean(), nullable=False, default=False),
        sa.Column('timezone', sa.String(64), nullable=False, default='UTC'),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('idx_calendar_owner', 'calendars', ['owner_id'])

    # Create ical_sources table
    op.create_table(
        'ical_sources',
        sa.Column('id', postgresql.UUID(as_uuid=False), nullable=False),
        sa.Column('calendar_id', postgresql.UUID(as_uuid=False), nullable=False),
        sa.Column('name', sa.String(255), nullable=False),
        sa.Column('url', sa.Text(), nullable=False),
        sa.Column('color', sa.String(7), nullable=False, default='#9e9e9e'),
        sa.Column('enabled', sa.Boolean(), nullable=False, default=True),
        sa.Column('sync_interval', sa.Integer(), nullable=False, default=30),
        sa.Column('last_sync', sa.DateTime(), nullable=True),
        sa.Column('last_sync_status', sa.String(50), nullable=True),
        sa.Column('last_sync_error', sa.Text(), nullable=True),
        sa.Column('events_count', sa.Integer(), nullable=False, default=0),
        sa.Column('created_by', sa.String(64), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['calendar_id'], ['calendars.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('calendar_id', 'url', name='uq_calendar_url')
    )
    op.create_index('idx_ical_source_calendar', 'ical_sources', ['calendar_id'])
    op.create_index('idx_ical_source_enabled', 'ical_sources', ['enabled'])

    # Create events table
    op.create_table(
        'events',
        sa.Column('id', postgresql.UUID(as_uuid=False), nullable=False),
        sa.Column('calendar_id', postgresql.UUID(as_uuid=False), nullable=False),
        sa.Column('title', sa.String(500), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('location', sa.String(500), nullable=True),
        sa.Column('start_time', sa.DateTime(), nullable=False),
        sa.Column('end_time', sa.DateTime(), nullable=False),
        sa.Column('all_day', sa.Boolean(), nullable=False, default=False),
        sa.Column('timezone', sa.String(64), nullable=False, default='UTC'),
        sa.Column('rrule', sa.Text(), nullable=True),
        sa.Column('recurrence_id', postgresql.UUID(as_uuid=False), nullable=True),
        sa.Column('is_exception', sa.Boolean(), nullable=False, default=False),
        sa.Column('original_start', sa.DateTime(), nullable=True),
        sa.Column('tags', postgresql.JSON(), nullable=True),
        sa.Column('metadata', postgresql.JSON(), nullable=True),
        sa.Column('color', sa.String(7), nullable=True),
        sa.Column('source', sa.String(20), nullable=False, default='internal'),
        sa.Column('ical_uid', sa.String(500), nullable=True),
        sa.Column('ical_source_id', postgresql.UUID(as_uuid=False), nullable=True),
        sa.Column('created_by', sa.String(64), nullable=True),
        sa.Column('reminder_sent', sa.Boolean(), nullable=False, default=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['calendar_id'], ['calendars.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['ical_source_id'], ['ical_sources.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['recurrence_id'], ['events.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('idx_event_calendar', 'events', ['calendar_id'])
    op.create_index('idx_event_start', 'events', ['start_time'])
    op.create_index('idx_event_end', 'events', ['end_time'])
    op.create_index('idx_event_source', 'events', ['source'])
    op.create_index('idx_event_ical_uid', 'events', ['ical_uid'])
    op.create_index('idx_event_recurrence', 'events', ['recurrence_id'])

    # Create reminders table
    op.create_table(
        'reminders',
        sa.Column('id', postgresql.UUID(as_uuid=False), nullable=False),
        sa.Column('event_id', postgresql.UUID(as_uuid=False), nullable=False),
        sa.Column('remind_at', sa.DateTime(), nullable=False),
        sa.Column('minutes_before', sa.Integer(), nullable=False, default=15),
        sa.Column('sent', sa.Boolean(), nullable=False, default=False),
        sa.Column('sent_at', sa.DateTime(), nullable=True),
        sa.Column('channel_id', sa.String(64), nullable=True),
        sa.Column('user_id', sa.String(64), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['event_id'], ['events.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('idx_reminder_remind_at', 'reminders', ['remind_at'])
    op.create_index('idx_reminder_sent', 'reminders', ['sent'])


def downgrade():
    op.drop_table('reminders')
    op.drop_table('events')
    op.drop_table('ical_sources')
    op.drop_table('calendars')
