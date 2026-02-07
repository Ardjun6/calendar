"""
iCal Source Management Service.
Handles CRUD operations for iCal subscriptions.
"""

import logging
from typing import Optional
from uuid import uuid4
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, and_
from sqlalchemy.ext.asyncio import AsyncSession

from src.database.models import Calendar, ICalSource, Event

logger = logging.getLogger(__name__)


def now_utc_naive() -> datetime:
    """
    Return current UTC time as a *naive* datetime.
    Required because DB columns are TIMESTAMP WITHOUT TIME ZONE.
    """
    return datetime.now(timezone.utc).replace(tzinfo=None)


class ICalSourceService:
    """Service for managing iCal source subscriptions."""

    def __init__(self, session: AsyncSession):
        self.session = session

    # ------------------------------------------------------------------
    # CREATE
    # ------------------------------------------------------------------
    async def add_source(
        self,
        owner_id: str,
        url: str,
        name: str = "iCal Import",
        color: str = "#9e9e9e",
        sync_interval: int = 30,
        calendar_id: Optional[str] = None,
    ) -> ICalSource:

        # Get or create calendar
        if calendar_id:
            result = await self.session.execute(
                select(Calendar).where(Calendar.id == calendar_id)
            )
            calendar = result.scalar_one_or_none()
            if not calendar or calendar.owner_id != owner_id:
                raise ValueError("Calendar not found or not owned by user")
        else:
            result = await self.session.execute(
                select(Calendar).where(
                    and_(
                        Calendar.owner_id == owner_id,
                        Calendar.is_default.is_(True),
                    )
                )
            )
            calendar = result.scalar_one_or_none()

            if not calendar:
                calendar = Calendar(
                    id=str(uuid4()),
                    name="My Calendar",
                    description="Default calendar",
                    owner_id=owner_id,
                    is_default=True,
                )
                self.session.add(calendar)
                await self.session.flush()

        # Prevent duplicate URLs
        result = await self.session.execute(
            select(ICalSource).where(
                and_(
                    ICalSource.calendar_id == calendar.id,
                    ICalSource.url == url,
                )
            )
        )
        if result.scalar_one_or_none():
            raise ValueError("iCal source already exists for this calendar")

        source = ICalSource(
            id=str(uuid4()),
            calendar_id=calendar.id,
            name=name,
            url=url,
            color=color,
            sync_interval=sync_interval,
            enabled=True,
            created_by=owner_id,
        )

        self.session.add(source)
        await self.session.flush()

        logger.info("Added iCal source '%s' for user %s", name, owner_id)
        return source

    # ------------------------------------------------------------------
    # READ
    # ------------------------------------------------------------------
    async def get_source(self, source_id: str) -> Optional[ICalSource]:
        result = await self.session.execute(
            select(ICalSource).where(ICalSource.id == source_id)
        )
        return result.scalar_one_or_none()

    async def get_source_by_short_id(
        self, short_id: str, owner_id: str
    ) -> Optional[ICalSource]:
        """Get an iCal source by short ID (first 8 characters) and owner."""
        result = await self.session.execute(
            select(ICalSource)
            .join(Calendar)
            .where(
                and_(
                    ICalSource.id.startswith(short_id),
                    Calendar.owner_id == owner_id,
                )
            )
        )
        return result.scalar_one_or_none()

    async def get_user_sources(self, owner_id: str) -> list[ICalSource]:
        result = await self.session.execute(
            select(ICalSource)
            .join(Calendar)
            .where(Calendar.owner_id == owner_id)
            .order_by(ICalSource.name)
        )
        return list(result.scalars().all())

    # ------------------------------------------------------------------
    # UPDATE
    # ------------------------------------------------------------------
    async def update_source(
        self,
        source_id: str,
        owner_id: str,
        **updates,
    ) -> Optional[ICalSource]:

        source = await self.get_source(source_id)
        if not source:
            return None

        result = await self.session.execute(
            select(Calendar).where(Calendar.id == source.calendar_id)
        )
        calendar = result.scalar_one_or_none()
        if not calendar or calendar.owner_id != owner_id:
            raise PermissionError("Not authorized")

        for field in ("name", "color", "sync_interval", "enabled"):
            if field in updates and updates[field] is not None:
                setattr(source, field, updates[field])

        source.updated_at = now_utc_naive()
        await self.session.flush()

        return source

    # ------------------------------------------------------------------
    # DELETE
    # ------------------------------------------------------------------
    async def delete_source(
        self,
        source_id: str,
        owner_id: str,
        delete_events: bool = True,
    ) -> bool:

        source = await self.get_source(source_id)
        if not source:
            return False

        result = await self.session.execute(
            select(Calendar).where(Calendar.id == source.calendar_id)
        )
        calendar = result.scalar_one_or_none()
        if not calendar or calendar.owner_id != owner_id:
            raise PermissionError("Not authorized")

        if delete_events:
            from sqlalchemy import delete
            await self.session.execute(
                delete(Event).where(Event.ical_source_id == source_id)
            )

        await self.session.delete(source)
        return True

    # ------------------------------------------------------------------
    # SYNC LOGIC (FIXED)
    # ------------------------------------------------------------------
    async def get_sources_due_for_sync(self) -> list[ICalSource]:
        """
        Determine sync eligibility *in Python*, not SQL.
        This avoids timezone-related DB crashes.
        """
        now = now_utc_naive()

        result = await self.session.execute(
            select(ICalSource).where(ICalSource.enabled.is_(True))
        )

        due_sources: list[ICalSource] = []

        for source in result.scalars().all():
            if source.last_sync is None:
                due_sources.append(source)
                continue

            last_sync = source.last_sync
            interval = timedelta(minutes=source.sync_interval)

            if now - last_sync >= interval:
                due_sources.append(source)

        return due_sources
