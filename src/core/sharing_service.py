"""
Sharing, Categories, and User Preferences Service.
Handles calendar sharing, event categories, and user settings.
"""

import logging
from datetime import datetime, time
from typing import Optional
from uuid import uuid4

from sqlalchemy import select, delete, and_, or_
from sqlalchemy.ext.asyncio import AsyncSession

from src.database.models import (
    Calendar, Event, CalendarShare, Category, UserPreferences
)
from .timezone_utils import now_utc_naive

logger = logging.getLogger(__name__)


class SharingService:
    """Service for calendar sharing operations."""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def share_calendar(
        self,
        calendar_id: str,
        owner_id: str,
        target_user_id: str,
        permission: str = "view"
    ) -> Optional[CalendarShare]:
        """
        Share a calendar with another user.

        Args:
            calendar_id: Calendar to share
            owner_id: Owner of the calendar (for verification)
            target_user_id: User to share with
            permission: 'view' or 'edit'

        Returns:
            CalendarShare record or None if failed
        """
        # Verify ownership
        result = await self.session.execute(
            select(Calendar).where(
                and_(
                    Calendar.id == calendar_id,
                    Calendar.owner_id == owner_id
                )
            )
        )
        calendar = result.scalar_one_or_none()

        if not calendar:
            return None

        # Check if already shared
        existing = await self.session.execute(
            select(CalendarShare).where(
                and_(
                    CalendarShare.calendar_id == calendar_id,
                    CalendarShare.user_id == target_user_id
                )
            )
        )
        share = existing.scalar_one_or_none()
        if share:
            # Update existing share
            share.permission = permission
            await self.session.flush()
            return share

        # Create new share
        share = CalendarShare(
            id=str(uuid4()),
            calendar_id=calendar_id,
            user_id=target_user_id,
            permission=permission,
            invited_by=owner_id,
        )
        self.session.add(share)
        await self.session.flush()

        logger.info(f"Shared calendar {calendar_id} with user {target_user_id} ({permission})")
        return share

    async def unshare_calendar(
        self,
        calendar_id: str,
        owner_id: str,
        target_user_id: str
    ) -> bool:
        """Remove a user's access to a calendar."""
        # Verify ownership
        result = await self.session.execute(
            select(Calendar).where(
                and_(
                    Calendar.id == calendar_id,
                    Calendar.owner_id == owner_id
                )
            )
        )
        if not result.scalar_one_or_none():
            return False

        await self.session.execute(
            delete(CalendarShare).where(
                and_(
                    CalendarShare.calendar_id == calendar_id,
                    CalendarShare.user_id == target_user_id
                )
            )
        )
        await self.session.flush()
        return True

    async def get_shared_calendars(self, user_id: str) -> list[tuple[Calendar, str]]:
        """
        Get all calendars shared with a user.

        Returns:
            List of (Calendar, permission) tuples
        """
        result = await self.session.execute(
            select(Calendar, CalendarShare.permission)
            .join(CalendarShare, Calendar.id == CalendarShare.calendar_id)
            .where(CalendarShare.user_id == user_id)
        )
        return list(result.all())

    async def get_calendar_shares(self, calendar_id: str, owner_id: str) -> list[CalendarShare]:
        """Get all shares for a calendar."""
        # Verify ownership
        result = await self.session.execute(
            select(Calendar).where(
                and_(
                    Calendar.id == calendar_id,
                    Calendar.owner_id == owner_id
                )
            )
        )
        if not result.scalar_one_or_none():
            return []

        result = await self.session.execute(
            select(CalendarShare).where(CalendarShare.calendar_id == calendar_id)
        )
        return list(result.scalars().all())

    async def can_view_calendar(self, calendar_id: str, user_id: str) -> bool:
        """Check if a user can view a calendar (owner or shared)."""
        result = await self.session.execute(
            select(Calendar).where(Calendar.id == calendar_id)
        )
        calendar = result.scalar_one_or_none()

        if not calendar:
            return False

        if calendar.owner_id == user_id:
            return True

        share = await self.session.execute(
            select(CalendarShare).where(
                and_(
                    CalendarShare.calendar_id == calendar_id,
                    CalendarShare.user_id == user_id
                )
            )
        )
        return share.scalar_one_or_none() is not None

    async def can_edit_calendar(self, calendar_id: str, user_id: str) -> bool:
        """Check if a user can edit a calendar (owner or edit permission)."""
        result = await self.session.execute(
            select(Calendar).where(Calendar.id == calendar_id)
        )
        calendar = result.scalar_one_or_none()

        if not calendar:
            return False

        if calendar.owner_id == user_id:
            return True

        share = await self.session.execute(
            select(CalendarShare).where(
                and_(
                    CalendarShare.calendar_id == calendar_id,
                    CalendarShare.user_id == user_id,
                    CalendarShare.permission == "edit"
                )
            )
        )
        return share.scalar_one_or_none() is not None


class CategoryService:
    """Service for event category operations."""

    def __init__(self, session: AsyncSession):
        self.session = session

    # Default categories with colors
    DEFAULT_CATEGORIES = [
        {"name": "Werk", "color": "#4285f4", "emoji": "💼"},
        {"name": "Persoonlijk", "color": "#34a853", "emoji": "🏠"},
        {"name": "Afspraak", "color": "#ea4335", "emoji": "📅"},
        {"name": "Vergadering", "color": "#fbbc04", "emoji": "👥"},
        {"name": "Sport", "color": "#ff6d01", "emoji": "🏃"},
        {"name": "Sociaal", "color": "#46bdc6", "emoji": "🎉"},
    ]

    async def get_or_create_defaults(self, user_id: str) -> list[Category]:
        """Get user's categories, creating defaults if none exist."""
        result = await self.session.execute(
            select(Category).where(Category.owner_id == user_id)
        )
        categories = list(result.scalars().all())

        if not categories:
            # Create defaults
            for cat_data in self.DEFAULT_CATEGORIES:
                cat = Category(
                    id=str(uuid4()),
                    owner_id=user_id,
                    name=cat_data["name"],
                    color=cat_data["color"],
                    emoji=cat_data["emoji"],
                )
                self.session.add(cat)
                categories.append(cat)
            await self.session.flush()

        return categories

    async def get_categories(self, user_id: str) -> list[Category]:
        """Get all categories for a user."""
        result = await self.session.execute(
            select(Category).where(Category.owner_id == user_id)
        )
        return list(result.scalars().all())

    async def get_category(self, category_id: str, user_id: str) -> Optional[Category]:
        """Get a specific category."""
        result = await self.session.execute(
            select(Category).where(
                and_(
                    Category.id == category_id,
                    Category.owner_id == user_id
                )
            )
        )
        return result.scalar_one_or_none()

    async def get_category_by_name(self, name: str, user_id: str) -> Optional[Category]:
        """Get a category by name."""
        result = await self.session.execute(
            select(Category).where(
                and_(
                    Category.name.ilike(name),
                    Category.owner_id == user_id
                )
            )
        )
        return result.scalar_one_or_none()

    async def create_category(
        self,
        user_id: str,
        name: str,
        color: str = "#3788d8",
        emoji: str = "📅"
    ) -> Category:
        """Create a new category."""
        category = Category(
            id=str(uuid4()),
            owner_id=user_id,
            name=name,
            color=color,
            emoji=emoji,
        )
        self.session.add(category)
        await self.session.flush()
        return category

    async def update_category(
        self,
        category_id: str,
        user_id: str,
        **updates
    ) -> Optional[Category]:
        """Update a category."""
        category = await self.get_category(category_id, user_id)
        if not category:
            return None

        for key, value in updates.items():
            if hasattr(category, key) and value is not None:
                setattr(category, key, value)

        await self.session.flush()
        return category

    async def delete_category(self, category_id: str, user_id: str) -> bool:
        """Delete a category (events keep their category_id but it becomes orphaned)."""
        result = await self.session.execute(
            delete(Category).where(
                and_(
                    Category.id == category_id,
                    Category.owner_id == user_id
                )
            )
        )
        await self.session.flush()
        return result.rowcount > 0

    async def auto_categorize(self, event: Event, user_id: str) -> Optional[str]:
        """
        Automatically categorize an event based on title keywords.

        Returns:
            Category ID if a match is found, None otherwise
        """
        categories = await self.get_categories(user_id)
        title_lower = event.title.lower()

        # Simple keyword matching
        keyword_map = {
            "meeting": "Vergadering",
            "vergadering": "Vergadering",
            "call": "Vergadering",
            "standup": "Vergadering",
            "sync": "Vergadering",
            "work": "Werk",
            "werk": "Werk",
            "kantoor": "Werk",
            "office": "Werk",
            "deadline": "Werk",
            "sport": "Sport",
            "gym": "Sport",
            "fitness": "Sport",
            "hardlopen": "Sport",
            "running": "Sport",
            "training": "Sport",
            "verjaardag": "Sociaal",
            "birthday": "Sociaal",
            "feest": "Sociaal",
            "party": "Sociaal",
            "borrel": "Sociaal",
            "dinner": "Sociaal",
            "lunch": "Sociaal",
            "tandarts": "Afspraak",
            "dokter": "Afspraak",
            "arts": "Afspraak",
            "huisarts": "Afspraak",
            "dentist": "Afspraak",
            "doctor": "Afspraak",
            "appointment": "Afspraak",
            "afspraak": "Afspraak",
        }

        for keyword, cat_name in keyword_map.items():
            if keyword in title_lower:
                for cat in categories:
                    if cat.name.lower() == cat_name.lower():
                        return cat.id

        return None


class PreferencesService:
    """Service for user preferences."""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_or_create(self, user_id: str) -> UserPreferences:
        """Get user preferences, creating with defaults if not exists."""
        result = await self.session.execute(
            select(UserPreferences).where(UserPreferences.user_id == user_id)
        )
        prefs = result.scalar_one_or_none()

        if not prefs:
            prefs = UserPreferences(user_id=user_id)
            self.session.add(prefs)
            await self.session.flush()

        return prefs

    async def update(self, user_id: str, **updates) -> UserPreferences:
        """Update user preferences."""
        prefs = await self.get_or_create(user_id)

        for key, value in updates.items():
            if hasattr(prefs, key) and value is not None:
                setattr(prefs, key, value)

        await self.session.flush()
        return prefs

    async def get_users_for_daily_digest(self, current_time: time) -> list[str]:
        """
        Get users who should receive daily digest at the current time.

        Args:
            current_time: Current time (HH:MM format string)

        Returns:
            List of user IDs
        """
        time_str = current_time.strftime("%H:%M") if isinstance(current_time, time) else current_time

        result = await self.session.execute(
            select(UserPreferences.user_id).where(
                and_(
                    UserPreferences.daily_digest_enabled == True,
                    UserPreferences.daily_digest_time == time_str
                )
            )
        )
        return [row[0] for row in result.all()]
