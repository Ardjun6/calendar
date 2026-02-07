"""
Team Collaboration Service
Handles workspaces, team management, and shared calendars.
"""

import logging
from datetime import datetime, timezone
from typing import Optional, List, Dict, Any
from uuid import uuid4
from enum import Enum

from sqlalchemy import select, and_, or_, delete
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
from sqlalchemy import String, Text, Boolean, Integer, DateTime, ForeignKey, JSON, Index, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID

logger = logging.getLogger(__name__)


def _now_utc_naive() -> datetime:
    """Get current UTC time as naive datetime."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


# =============================================================================
# MODELS
# =============================================================================

from src.database.models import Base


class WorkspaceRole(str, Enum):
    """Roles within a workspace."""
    OWNER = "owner"
    ADMIN = "admin"
    MEMBER = "member"
    VIEWER = "viewer"


class InviteStatus(str, Enum):
    """Status of workspace invitations."""
    PENDING = "pending"
    ACCEPTED = "accepted"
    DECLINED = "declined"
    EXPIRED = "expired"


class Workspace(Base):
    """Workspace model for team collaboration."""
    
    __tablename__ = "workspaces"
    
    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    slug: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    
    # Settings
    color: Mapped[str] = mapped_column(String(7), default="#6366f1")
    icon: Mapped[str] = mapped_column(String(10), default="👥")
    is_personal: Mapped[bool] = mapped_column(Boolean, default=False)
    
    # Features
    allow_guest_access: Mapped[bool] = mapped_column(Boolean, default=False)
    default_calendar_visibility: Mapped[str] = mapped_column(String(20), default="team")  # team, private
    
    # Limits
    max_members: Mapped[int] = mapped_column(Integer, default=50)
    max_calendars: Mapped[int] = mapped_column(Integer, default=20)
    
    # Metadata
    created_by: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now_utc_naive, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now_utc_naive, onupdate=_now_utc_naive, nullable=False)
    
    __table_args__ = (
        Index("idx_workspace_slug", "slug"),
        Index("idx_workspace_created_by", "created_by"),
    )
    
    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "slug": self.slug,
            "color": self.color,
            "icon": self.icon,
            "is_personal": self.is_personal,
            "allow_guest_access": self.allow_guest_access,
            "max_members": self.max_members,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class WorkspaceMember(Base):
    """Workspace membership model."""
    
    __tablename__ = "workspace_members"
    
    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    workspace_id: Mapped[str] = mapped_column(UUID(as_uuid=False), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[str] = mapped_column(String(64), nullable=False)
    
    role: Mapped[str] = mapped_column(String(20), default=WorkspaceRole.MEMBER.value, nullable=False)
    
    # Preferences
    notifications_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    
    joined_at: Mapped[datetime] = mapped_column(DateTime, default=_now_utc_naive, nullable=False)
    last_active: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    
    __table_args__ = (
        Index("idx_member_workspace", "workspace_id"),
        Index("idx_member_user", "user_id"),
        UniqueConstraint("workspace_id", "user_id", name="uq_workspace_user"),
    )
    
    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "workspace_id": self.workspace_id,
            "user_id": self.user_id,
            "role": self.role,
            "notifications_enabled": self.notifications_enabled,
            "joined_at": self.joined_at.isoformat() if self.joined_at else None,
        }


class WorkspaceInvite(Base):
    """Workspace invitation model."""
    
    __tablename__ = "workspace_invites"
    
    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    workspace_id: Mapped[str] = mapped_column(UUID(as_uuid=False), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False)
    
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(20), default=WorkspaceRole.MEMBER.value, nullable=False)
    
    token: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    status: Mapped[str] = mapped_column(String(20), default=InviteStatus.PENDING.value, nullable=False)
    
    invited_by: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now_utc_naive, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    responded_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    
    __table_args__ = (
        Index("idx_invite_workspace", "workspace_id"),
        Index("idx_invite_email", "email"),
        Index("idx_invite_token", "token"),
    )


class SharedCalendar(Base):
    """Shared calendar within a workspace."""
    
    __tablename__ = "shared_calendars"
    
    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    workspace_id: Mapped[str] = mapped_column(UUID(as_uuid=False), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False)
    calendar_id: Mapped[str] = mapped_column(UUID(as_uuid=False), ForeignKey("calendars.id", ondelete="CASCADE"), nullable=False)
    
    visibility: Mapped[str] = mapped_column(String(20), default="team", nullable=False)  # team, private, public
    can_edit: Mapped[bool] = mapped_column(Boolean, default=False)
    
    shared_by: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now_utc_naive, nullable=False)
    
    __table_args__ = (
        Index("idx_shared_workspace", "workspace_id"),
        Index("idx_shared_calendar", "calendar_id"),
        UniqueConstraint("workspace_id", "calendar_id", name="uq_workspace_calendar"),
    )


# =============================================================================
# SERVICE
# =============================================================================

class TeamService:
    """Service for team collaboration features."""
    
    def __init__(self, session: AsyncSession):
        self.session = session
    
    # -------------------------------------------------------------------------
    # Workspace Management
    # -------------------------------------------------------------------------
    
    async def create_workspace(
        self,
        name: str,
        owner_id: str,
        description: Optional[str] = None,
        is_personal: bool = False,
    ) -> Workspace:
        """Create a new workspace."""
        import re
        import secrets
        
        # Generate slug from name
        slug = re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-')
        
        # Check if slug exists and make unique if needed
        result = await self.session.execute(
            select(Workspace).where(Workspace.slug.like(f"{slug}%"))
        )
        existing = result.scalars().all()
        if existing:
            slug = f"{slug}-{secrets.token_hex(4)}"
        
        workspace = Workspace(
            name=name,
            description=description,
            slug=slug,
            is_personal=is_personal,
            created_by=owner_id,
        )
        self.session.add(workspace)
        await self.session.flush()
        
        # Add owner as member
        member = WorkspaceMember(
            workspace_id=workspace.id,
            user_id=owner_id,
            role=WorkspaceRole.OWNER.value,
        )
        self.session.add(member)
        
        logger.info(f"Workspace created: {name} ({workspace.id}) by {owner_id}")
        return workspace
    
    async def get_workspace(self, workspace_id: str) -> Optional[Workspace]:
        """Get a workspace by ID."""
        result = await self.session.execute(
            select(Workspace).where(Workspace.id == workspace_id)
        )
        return result.scalar_one_or_none()
    
    async def get_workspace_by_slug(self, slug: str) -> Optional[Workspace]:
        """Get a workspace by slug."""
        result = await self.session.execute(
            select(Workspace).where(Workspace.slug == slug)
        )
        return result.scalar_one_or_none()
    
    async def get_user_workspaces(self, user_id: str) -> List[Dict[str, Any]]:
        """Get all workspaces a user is a member of."""
        result = await self.session.execute(
            select(Workspace, WorkspaceMember)
            .join(WorkspaceMember, Workspace.id == WorkspaceMember.workspace_id)
            .where(WorkspaceMember.user_id == user_id)
            .order_by(Workspace.name)
        )
        
        workspaces = []
        for workspace, member in result:
            ws_dict = workspace.to_dict()
            ws_dict["role"] = member.role
            ws_dict["joined_at"] = member.joined_at.isoformat() if member.joined_at else None
            workspaces.append(ws_dict)
        
        return workspaces
    
    async def update_workspace(
        self,
        workspace_id: str,
        user_id: str,
        **updates
    ) -> Optional[Workspace]:
        """Update workspace settings."""
        # Check permission
        if not await self._has_permission(workspace_id, user_id, [WorkspaceRole.OWNER, WorkspaceRole.ADMIN]):
            return None
        
        workspace = await self.get_workspace(workspace_id)
        if not workspace:
            return None
        
        allowed_fields = ['name', 'description', 'color', 'icon', 'allow_guest_access', 'default_calendar_visibility']
        for field, value in updates.items():
            if field in allowed_fields and value is not None:
                setattr(workspace, field, value)
        
        await self.session.flush()
        return workspace
    
    async def delete_workspace(self, workspace_id: str, user_id: str) -> bool:
        """Delete a workspace (owner only)."""
        if not await self._has_permission(workspace_id, user_id, [WorkspaceRole.OWNER]):
            return False
        
        await self.session.execute(
            delete(Workspace).where(Workspace.id == workspace_id)
        )
        
        logger.info(f"Workspace deleted: {workspace_id} by {user_id}")
        return True
    
    # -------------------------------------------------------------------------
    # Member Management
    # -------------------------------------------------------------------------
    
    async def get_workspace_members(self, workspace_id: str) -> List[Dict[str, Any]]:
        """Get all members of a workspace."""
        result = await self.session.execute(
            select(WorkspaceMember)
            .where(WorkspaceMember.workspace_id == workspace_id)
            .order_by(WorkspaceMember.joined_at)
        )
        
        return [m.to_dict() for m in result.scalars().all()]
    
    async def add_member(
        self,
        workspace_id: str,
        user_id: str,
        role: WorkspaceRole = WorkspaceRole.MEMBER,
        added_by: Optional[str] = None,
    ) -> Optional[WorkspaceMember]:
        """Add a member to a workspace."""
        # Check if already a member
        result = await self.session.execute(
            select(WorkspaceMember).where(
                and_(
                    WorkspaceMember.workspace_id == workspace_id,
                    WorkspaceMember.user_id == user_id,
                )
            )
        )
        if result.scalar_one_or_none():
            return None  # Already a member
        
        # Check max members
        workspace = await self.get_workspace(workspace_id)
        if not workspace:
            return None
        
        members = await self.get_workspace_members(workspace_id)
        if len(members) >= workspace.max_members:
            return None  # At capacity
        
        member = WorkspaceMember(
            workspace_id=workspace_id,
            user_id=user_id,
            role=role.value,
        )
        self.session.add(member)
        await self.session.flush()
        
        logger.info(f"Member {user_id} added to workspace {workspace_id} with role {role.value}")
        return member
    
    async def update_member_role(
        self,
        workspace_id: str,
        member_user_id: str,
        new_role: WorkspaceRole,
        updated_by: str,
    ) -> bool:
        """Update a member's role."""
        # Check permission (only owner/admin can change roles)
        if not await self._has_permission(workspace_id, updated_by, [WorkspaceRole.OWNER, WorkspaceRole.ADMIN]):
            return False
        
        # Cannot change owner's role
        result = await self.session.execute(
            select(WorkspaceMember).where(
                and_(
                    WorkspaceMember.workspace_id == workspace_id,
                    WorkspaceMember.user_id == member_user_id,
                )
            )
        )
        member = result.scalar_one_or_none()
        if not member:
            return False
        
        if member.role == WorkspaceRole.OWNER.value:
            return False  # Cannot demote owner
        
        member.role = new_role.value
        await self.session.flush()
        return True
    
    async def remove_member(
        self,
        workspace_id: str,
        member_user_id: str,
        removed_by: str,
    ) -> bool:
        """Remove a member from a workspace."""
        # Members can remove themselves, admin/owner can remove others
        is_self = member_user_id == removed_by
        has_permission = await self._has_permission(workspace_id, removed_by, [WorkspaceRole.OWNER, WorkspaceRole.ADMIN])
        
        if not is_self and not has_permission:
            return False
        
        # Cannot remove owner
        result = await self.session.execute(
            select(WorkspaceMember).where(
                and_(
                    WorkspaceMember.workspace_id == workspace_id,
                    WorkspaceMember.user_id == member_user_id,
                )
            )
        )
        member = result.scalar_one_or_none()
        if not member or member.role == WorkspaceRole.OWNER.value:
            return False
        
        await self.session.delete(member)
        await self.session.flush()
        
        logger.info(f"Member {member_user_id} removed from workspace {workspace_id}")
        return True
    
    # -------------------------------------------------------------------------
    # Invitations
    # -------------------------------------------------------------------------
    
    async def create_invite(
        self,
        workspace_id: str,
        email: str,
        role: WorkspaceRole,
        invited_by: str,
        expires_in_days: int = 7,
    ) -> Optional[WorkspaceInvite]:
        """Create an invitation to join a workspace."""
        import secrets
        
        if not await self._has_permission(workspace_id, invited_by, [WorkspaceRole.OWNER, WorkspaceRole.ADMIN]):
            return None
        
        # Check for existing pending invite
        result = await self.session.execute(
            select(WorkspaceInvite).where(
                and_(
                    WorkspaceInvite.workspace_id == workspace_id,
                    WorkspaceInvite.email == email.lower(),
                    WorkspaceInvite.status == InviteStatus.PENDING.value,
                )
            )
        )
        if result.scalar_one_or_none():
            return None  # Already invited
        
        from datetime import timedelta
        
        invite = WorkspaceInvite(
            workspace_id=workspace_id,
            email=email.lower(),
            role=role.value,
            token=secrets.token_urlsafe(32),
            invited_by=invited_by,
            expires_at=_now_utc_naive() + timedelta(days=expires_in_days),
        )
        self.session.add(invite)
        await self.session.flush()
        
        logger.info(f"Invite created for {email} to workspace {workspace_id}")
        return invite
    
    async def accept_invite(self, token: str, user_id: str) -> Optional[WorkspaceMember]:
        """Accept a workspace invitation."""
        result = await self.session.execute(
            select(WorkspaceInvite).where(
                and_(
                    WorkspaceInvite.token == token,
                    WorkspaceInvite.status == InviteStatus.PENDING.value,
                    WorkspaceInvite.expires_at > _now_utc_naive(),
                )
            )
        )
        invite = result.scalar_one_or_none()
        if not invite:
            return None
        
        # Update invite status
        invite.status = InviteStatus.ACCEPTED.value
        invite.responded_at = _now_utc_naive()
        
        # Add member
        member = await self.add_member(
            invite.workspace_id,
            user_id,
            WorkspaceRole(invite.role),
        )
        
        return member
    
    async def decline_invite(self, token: str) -> bool:
        """Decline a workspace invitation."""
        result = await self.session.execute(
            select(WorkspaceInvite).where(
                and_(
                    WorkspaceInvite.token == token,
                    WorkspaceInvite.status == InviteStatus.PENDING.value,
                )
            )
        )
        invite = result.scalar_one_or_none()
        if not invite:
            return False
        
        invite.status = InviteStatus.DECLINED.value
        invite.responded_at = _now_utc_naive()
        await self.session.flush()
        return True
    
    # -------------------------------------------------------------------------
    # Calendar Sharing
    # -------------------------------------------------------------------------
    
    async def share_calendar(
        self,
        workspace_id: str,
        calendar_id: str,
        shared_by: str,
        visibility: str = "team",
        can_edit: bool = False,
    ) -> Optional[SharedCalendar]:
        """Share a calendar with a workspace."""
        if not await self._has_permission(workspace_id, shared_by, [WorkspaceRole.OWNER, WorkspaceRole.ADMIN, WorkspaceRole.MEMBER]):
            return None
        
        # Check if already shared
        result = await self.session.execute(
            select(SharedCalendar).where(
                and_(
                    SharedCalendar.workspace_id == workspace_id,
                    SharedCalendar.calendar_id == calendar_id,
                )
            )
        )
        if result.scalar_one_or_none():
            return None  # Already shared
        
        shared = SharedCalendar(
            workspace_id=workspace_id,
            calendar_id=calendar_id,
            visibility=visibility,
            can_edit=can_edit,
            shared_by=shared_by,
        )
        self.session.add(shared)
        await self.session.flush()
        return shared
    
    async def get_workspace_calendars(self, workspace_id: str) -> List[Dict[str, Any]]:
        """Get all calendars shared in a workspace."""
        from src.database.models import Calendar
        
        result = await self.session.execute(
            select(SharedCalendar, Calendar)
            .join(Calendar, SharedCalendar.calendar_id == Calendar.id)
            .where(SharedCalendar.workspace_id == workspace_id)
        )
        
        calendars = []
        for shared, calendar in result:
            cal_dict = {
                "id": calendar.id,
                "name": calendar.name,
                "color": calendar.color,
                "owner_id": calendar.owner_id,
                "visibility": shared.visibility,
                "can_edit": shared.can_edit,
                "shared_by": shared.shared_by,
            }
            calendars.append(cal_dict)
        
        return calendars
    
    # -------------------------------------------------------------------------
    # Helper Methods
    # -------------------------------------------------------------------------
    
    async def _has_permission(
        self,
        workspace_id: str,
        user_id: str,
        required_roles: List[WorkspaceRole],
    ) -> bool:
        """Check if a user has the required role in a workspace."""
        result = await self.session.execute(
            select(WorkspaceMember).where(
                and_(
                    WorkspaceMember.workspace_id == workspace_id,
                    WorkspaceMember.user_id == user_id,
                )
            )
        )
        member = result.scalar_one_or_none()
        if not member:
            return False
        
        return member.role in [r.value for r in required_roles]
    
    async def get_member_role(self, workspace_id: str, user_id: str) -> Optional[WorkspaceRole]:
        """Get a user's role in a workspace."""
        result = await self.session.execute(
            select(WorkspaceMember).where(
                and_(
                    WorkspaceMember.workspace_id == workspace_id,
                    WorkspaceMember.user_id == user_id,
                )
            )
        )
        member = result.scalar_one_or_none()
        if not member:
            return None
        
        return WorkspaceRole(member.role)
