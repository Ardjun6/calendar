"""Add workspaces and collaboration tables

Revision ID: 004_add_workspaces
Revises: 003_add_users
Create Date: 2024-01-16 10:00:00.000000
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '004_add_workspaces'
down_revision = '003_add_users'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Create workspaces table
    op.create_table(
        'workspaces',
        sa.Column('id', postgresql.UUID(as_uuid=False), primary_key=True),
        sa.Column('name', sa.String(255), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('slug', sa.String(100), nullable=False, unique=True),
        sa.Column('color', sa.String(7), default='#6366f1', nullable=False),
        sa.Column('icon', sa.String(10), default='👥', nullable=False),
        sa.Column('is_personal', sa.Boolean(), default=False, nullable=False),
        sa.Column('allow_guest_access', sa.Boolean(), default=False, nullable=False),
        sa.Column('default_calendar_visibility', sa.String(20), default='team', nullable=False),
        sa.Column('max_members', sa.Integer(), default=50, nullable=False),
        sa.Column('max_calendars', sa.Integer(), default=20, nullable=False),
        sa.Column('created_by', sa.String(64), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.text('NOW()')),
        sa.Column('updated_at', sa.DateTime(), nullable=False, server_default=sa.text('NOW()')),
    )
    op.create_index('idx_workspace_slug', 'workspaces', ['slug'])
    op.create_index('idx_workspace_created_by', 'workspaces', ['created_by'])
    
    # Create workspace_members table
    op.create_table(
        'workspace_members',
        sa.Column('id', postgresql.UUID(as_uuid=False), primary_key=True),
        sa.Column('workspace_id', postgresql.UUID(as_uuid=False), sa.ForeignKey('workspaces.id', ondelete='CASCADE'), nullable=False),
        sa.Column('user_id', sa.String(64), nullable=False),
        sa.Column('role', sa.String(20), default='member', nullable=False),
        sa.Column('notifications_enabled', sa.Boolean(), default=True, nullable=False),
        sa.Column('joined_at', sa.DateTime(), nullable=False, server_default=sa.text('NOW()')),
        sa.Column('last_active', sa.DateTime(), nullable=True),
    )
    op.create_index('idx_member_workspace', 'workspace_members', ['workspace_id'])
    op.create_index('idx_member_user', 'workspace_members', ['user_id'])
    op.create_unique_constraint('uq_workspace_user', 'workspace_members', ['workspace_id', 'user_id'])
    
    # Create workspace_invites table
    op.create_table(
        'workspace_invites',
        sa.Column('id', postgresql.UUID(as_uuid=False), primary_key=True),
        sa.Column('workspace_id', postgresql.UUID(as_uuid=False), sa.ForeignKey('workspaces.id', ondelete='CASCADE'), nullable=False),
        sa.Column('email', sa.String(255), nullable=False),
        sa.Column('role', sa.String(20), default='member', nullable=False),
        sa.Column('token', sa.String(255), nullable=False, unique=True),
        sa.Column('status', sa.String(20), default='pending', nullable=False),
        sa.Column('invited_by', sa.String(64), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.text('NOW()')),
        sa.Column('expires_at', sa.DateTime(), nullable=False),
        sa.Column('responded_at', sa.DateTime(), nullable=True),
    )
    op.create_index('idx_invite_workspace', 'workspace_invites', ['workspace_id'])
    op.create_index('idx_invite_email', 'workspace_invites', ['email'])
    op.create_index('idx_invite_token', 'workspace_invites', ['token'])
    
    # Create shared_calendars table
    op.create_table(
        'shared_calendars',
        sa.Column('id', postgresql.UUID(as_uuid=False), primary_key=True),
        sa.Column('workspace_id', postgresql.UUID(as_uuid=False), sa.ForeignKey('workspaces.id', ondelete='CASCADE'), nullable=False),
        sa.Column('calendar_id', postgresql.UUID(as_uuid=False), sa.ForeignKey('calendars.id', ondelete='CASCADE'), nullable=False),
        sa.Column('visibility', sa.String(20), default='team', nullable=False),
        sa.Column('can_edit', sa.Boolean(), default=False, nullable=False),
        sa.Column('shared_by', sa.String(64), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.text('NOW()')),
    )
    op.create_index('idx_shared_workspace', 'shared_calendars', ['workspace_id'])
    op.create_index('idx_shared_calendar', 'shared_calendars', ['calendar_id'])
    op.create_unique_constraint('uq_workspace_calendar', 'shared_calendars', ['workspace_id', 'calendar_id'])


def downgrade() -> None:
    op.drop_table('shared_calendars')
    op.drop_table('workspace_invites')
    op.drop_table('workspace_members')
    op.drop_table('workspaces')
