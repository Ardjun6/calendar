"""
Core Calendar Service - Event Management.
Handles all CRUD operations for events.

Note: All datetimes stored in the database are naive UTC.
Use to_utc_naive() for converting to DB format.
"""

import logging
from datetime import datetime, timedelta
from typing import Optional, Any
from uuid import uuid4

from sqlalchemy import select, delete, and_, or_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.database.models import Calendar, Event, Reminder
from .recurrence import RecurrenceEngine, expand_recurring_event
from .timezone_utils import (
    to_utc_naive,
    now_utc_naive,
    get_day_bounds,
    get_week_bounds,
)

logger = logging.getLogger(__name__)


class CalendarService:
    """Service for managing calendars and events."""

    def __init__(self, session: AsyncSession):
        self.session = session
        self.recurrence_engine = RecurrenceEngine()

    # =========================================================================
    # CALENDAR OPERATIONS
    # =========================================================================

    async def get_or_create_default_calendar(
        self,
        owner_id: str,
        timezone: str = "UTC"
    ) -> Calendar:
        """Get or create the default calendar for a user."""
        # Try to find existing default calendar
        result = await self.session.execute(
            select(Calendar).where(
                and_(
                    Calendar.owner_id == owner_id,
                    Calendar.is_default == True
                )
            )
        )
        calendar = result.scalar_one_or_none()

        if calendar:
            return calendar

        # Create new default calendar
        calendar = Calendar(
            id=str(uuid4()),
            name="My Calendar",
            description="Default calendar",
            owner_id=owner_id,
            is_default=True,
            timezone=timezone,
        )
        self.session.add(calendar)
        await self.session.flush()

        logger.info(f"Created default calendar for user {owner_id}")
        return calendar

    async def get_default_calendar(self, owner_id: str) -> Optional[Calendar]:
        """Get the default calendar for a user (without creating one)."""
        result = await self.session.execute(
            select(Calendar).where(
                and_(
                    Calendar.owner_id == owner_id,
                    Calendar.is_default == True
                )
            )
        )
        return result.scalar_one_or_none()

    async def get_calendar(self, calendar_id: str) -> Optional[Calendar]:
        """Get a calendar by ID."""
        result = await self.session.execute(
            select(Calendar).where(Calendar.id == calendar_id)
        )
        return result.scalar_one_or_none()

    async def get_user_calendars(self, owner_id: str) -> list[Calendar]:
        """Get all calendars for a user."""
        result = await self.session.execute(
            select(Calendar).where(Calendar.owner_id == owner_id)
        )
        return list(result.scalars().all())

    # =========================================================================
    # EVENT CRUD OPERATIONS
    # =========================================================================

    async def create_event(
        self,
        owner_id: str,
        title: str,
        start_time: datetime,
        end_time: datetime,
        timezone: str = "UTC",
        description: Optional[str] = None,
        location: Optional[str] = None,
        all_day: bool = False,
        rrule: Optional[str] = None,
        tags: Optional[list[str]] = None,
        metadata: Optional[dict[str, Any]] = None,
        color: Optional[str] = None,
        calendar_id: Optional[str] = None,
        create_reminder: bool = True,
        reminder_minutes: int = 15,
    ) -> Event:
        """Create a new event."""
        # Get or create calendar
        if calendar_id:
            calendar = await self.get_calendar(calendar_id)
            if not calendar:
                raise ValueError(f"Calendar {calendar_id} not found")
        else:
            calendar = await self.get_or_create_default_calendar(owner_id, timezone)

        # Convert times to naive UTC for database storage
        start_utc = to_utc_naive(start_time, timezone)
        end_utc = to_utc_naive(end_time, timezone)

        # Get current time as naive UTC
        now = now_utc_naive()

        # Create event
        event = Event(
            id=str(uuid4()),
            calendar_id=calendar.id,
            title=title,
            description=description,
            location=location,
            start_time=start_utc,
            end_time=end_utc,
            all_day=all_day,
            timezone=timezone,
            rrule=rrule,
            tags=tags or [],
            meta=metadata or {},
            color=color,
            source="internal",
            created_by=owner_id,
            created_at=now,
            updated_at=now,
        )

        self.session.add(event)
        await self.session.flush()

        # Create reminder if enabled
        if create_reminder and not all_day:
            await self._create_reminder(event, reminder_minutes)

        logger.info(f"Created event '{title}' for user {owner_id}")
        return event

    async def get_event(self, event_id: str) -> Optional[Event]:
        """Get an event by ID."""
        result = await self.session.execute(
            select(Event)
            .options(selectinload(Event.calendar))
            .where(Event.id == event_id)
        )
        return result.scalar_one_or_none()

    async def get_event_by_short_id(
        self,
        short_id: str,
        owner_id: str
    ) -> Optional[Event]:
        """Get an event by short ID (first 8 characters)."""
        result = await self.session.execute(
            select(Event)
            .join(Calendar)
            .where(
                and_(
                    Event.id.startswith(short_id),
                    Calendar.owner_id == owner_id
                )
            )
        )
        return result.scalar_one_or_none()

    async def update_event(
        self,
        event_id: str,
        owner_id: str,
        **updates
    ) -> Optional[Event]:
        """Update an event."""
        event = await self.get_event(event_id)

        if not event:
            return None

        # Verify ownership
        calendar = await self.get_calendar(event.calendar_id)
        if not calendar or calendar.owner_id != owner_id:
            raise PermissionError("Not authorized to update this event")

        # Handle timezone conversion for time updates (use naive UTC for DB)
        timezone = updates.pop("timezone", event.timezone)

        if "start_time" in updates:
            updates["start_time"] = to_utc_naive(updates["start_time"], timezone)
        if "end_time" in updates:
            updates["end_time"] = to_utc_naive(updates["end_time"], timezone)

        # Apply updates
        for key, value in updates.items():
            if hasattr(event, key) and value is not None:
                setattr(event, key, value)

        event.updated_at = now_utc_naive()
        await self.session.flush()

        logger.info(f"Updated event {event_id}")
        return event

    async def delete_event(
        self,
        event_id: str,
        owner_id: str,
        delete_series: bool = False
    ) -> bool:
        """Delete an event."""
        event = await self.get_event(event_id)

        if not event:
            return False

        # Verify ownership
        calendar = await self.get_calendar(event.calendar_id)
        if not calendar or calendar.owner_id != owner_id:
            raise PermissionError("Not authorized to delete this event")

        if delete_series and event.rrule:
            # Delete all events in the series
            if event.recurrence_id:
                # This is an instance, delete from parent
                parent_id = event.recurrence_id
            else:
                parent_id = event.id

            await self.session.execute(
                delete(Event).where(
                    or_(
                        Event.id == parent_id,
                        Event.recurrence_id == parent_id
                    )
                )
            )
            logger.info(f"Deleted event series {parent_id}")
        else:
            # Delete single event
            await self.session.delete(event)
            logger.info(f"Deleted event {event_id}")

        return True

    # =========================================================================
    # EVENT QUERIES
    # =========================================================================

    async def get_events_for_day(
        self,
        owner_id: str,
        date: datetime,
        timezone: str = "UTC",
        include_recurring: bool = True
    ) -> list[Event]:
        """Get all events for a specific day."""
        start_utc, end_utc = get_day_bounds(date, timezone)
        return await self._query_events(
            owner_id, start_utc, end_utc, timezone, include_recurring
        )

    async def get_events_for_week(
        self,
        owner_id: str,
        date: Optional[datetime] = None,
        timezone: str = "UTC",
        include_recurring: bool = True
    ) -> list[Event]:
        """Get all events for a week."""
        if date is None:
            date = now_utc_naive()

        start_utc, end_utc = get_week_bounds(date, timezone)
        return await self._query_events(
            owner_id, start_utc, end_utc, timezone, include_recurring
        )

    async def get_events_in_range(
        self,
        owner_id: str,
        start: datetime,
        end: datetime,
        timezone: str = "UTC",
        include_recurring: bool = True
    ) -> list[Event]:
        """Get all events in a date range."""
        start_utc = to_utc_naive(start, timezone)
        end_utc = to_utc_naive(end, timezone)
        return await self._query_events(
            owner_id, start_utc, end_utc, timezone, include_recurring
        )

    async def _query_events(
        self,
        owner_id: str,
        start_utc: datetime,
        end_utc: datetime,
        timezone: str,
        include_recurring: bool
    ) -> list[Event]:
        """Internal method to query events."""
        # Get non-recurring events in range
        result = await self.session.execute(
            select(Event)
            .join(Calendar)
            .where(
                and_(
                    Calendar.owner_id == owner_id,
                    Event.start_time >= start_utc,
                    Event.start_time < end_utc,
                    Event.rrule.is_(None)  # Non-recurring only
                )
            )
            .order_by(Event.start_time)
        )
        events = list(result.scalars().all())

        if include_recurring:
            # Get recurring events that might fall in range
            result = await self.session.execute(
                select(Event)
                .join(Calendar)
                .where(
                    and_(
                        Calendar.owner_id == owner_id,
                        Event.rrule.isnot(None),
                        Event.recurrence_id.is_(None)  # Parent events only
                    )
                )
            )
            recurring_events = list(result.scalars().all())

            # Expand recurring events into instances
            # Note: expand_recurring_event expects naive datetimes (same as DB)
            for event in recurring_events:
                instances = expand_recurring_event(
                    event,
                    start_utc,  # Already naive UTC
                    end_utc,    # Already naive UTC
                    timezone
                )
                events.extend(instances)

        # Sort by start time
        events.sort(key=lambda e: e.start_time)
        return events

    async def search_events(
        self,
        owner_id: str,
        query: str,
        limit: int = 20
    ) -> list[Event]:
        """Search events by title."""
        result = await self.session.execute(
            select(Event)
            .join(Calendar)
            .where(
                and_(
                    Calendar.owner_id == owner_id,
                    Event.title.ilike(f"%{query}%")
                )
            )
            .order_by(Event.start_time.desc())
            .limit(limit)
        )
        return list(result.scalars().all())

    async def smart_search_events(
        self,
        owner_id: str,
        keywords: list[str],
        date_from: Optional[datetime] = None,
        date_to: Optional[datetime] = None,
        time_from: Optional[tuple[int, int]] = None,
        time_to: Optional[tuple[int, int]] = None,
        timezone: str = "UTC",
        limit: int = 50
    ) -> list[Event]:
        """
        Smart search with date/time filters.

        Args:
            owner_id: User ID
            keywords: List of keywords to match in title/description
            date_from: Start of date range (inclusive)
            date_to: End of date range (inclusive)
            time_from: Start of time range (hour, minute)
            time_to: End of time range (hour, minute)
            timezone: Timezone for interpretation
            limit: Maximum results

        Returns:
            List of matching events
        """
        conditions = [Calendar.owner_id == owner_id]

        # Add keyword conditions (match any keyword in title or description)
        if keywords:
            keyword_conditions = []
            for kw in keywords:
                keyword_conditions.append(Event.title.ilike(f"%{kw}%"))
                keyword_conditions.append(Event.description.ilike(f"%{kw}%"))
            conditions.append(or_(*keyword_conditions))

        # Add date range conditions
        if date_from is not None:
            start_utc = to_utc_naive(
                datetime.combine(date_from, datetime.min.time()),
                timezone
            )
            conditions.append(Event.start_time >= start_utc)

        if date_to is not None:
            end_utc = to_utc_naive(
                datetime.combine(date_to, datetime.max.time()),
                timezone
            )
            conditions.append(Event.start_time <= end_utc)

        # Execute query
        result = await self.session.execute(
            select(Event)
            .join(Calendar)
            .where(and_(*conditions))
            .order_by(Event.start_time.desc())
            .limit(limit)
        )
        events = list(result.scalars().all())

        # Filter by time of day if specified (done in Python since SQL is complex)
        if time_from is not None or time_to is not None:
            from .timezone_utils import from_utc

            filtered = []
            for event in events:
                local_time = from_utc(event.start_time, timezone)
                event_hour = local_time.hour
                event_minute = local_time.minute
                event_minutes = event_hour * 60 + event_minute

                if time_from is not None:
                    from_minutes = time_from[0] * 60 + time_from[1]
                    if event_minutes < from_minutes:
                        continue

                if time_to is not None:
                    to_minutes = time_to[0] * 60 + time_to[1]
                    if event_minutes > to_minutes:
                        continue

                filtered.append(event)

            events = filtered

        return events

    async def find_event_by_date_and_title(
        self,
        owner_id: str,
        date: datetime,
        title: str,
        timezone: str = "UTC"
    ) -> Optional[Event]:
        """Find an event by date and title."""
        start_utc, end_utc = get_day_bounds(date, timezone)

        result = await self.session.execute(
            select(Event)
            .join(Calendar)
            .where(
                and_(
                    Calendar.owner_id == owner_id,
                    Event.start_time >= start_utc,
                    Event.start_time < end_utc,
                    Event.title.ilike(f"%{title}%")
                )
            )
        )
        return result.scalar_one_or_none()

    # =========================================================================
    # CONFLICT DETECTION
    # =========================================================================

    async def find_conflicts(
        self,
        owner_id: str,
        start_time: datetime,
        end_time: datetime,
        exclude_event_id: Optional[str] = None,
        timezone: str = "UTC"
    ) -> list[Event]:
        """
        Find events that overlap with the given time range.

        Two events conflict if:
        - A starts before B ends AND A ends after B starts

        Args:
            owner_id: User ID
            start_time: Start of the time range
            end_time: End of the time range
            exclude_event_id: Event ID to exclude (for updates)
            timezone: Timezone for the times

        Returns:
            List of conflicting events
        """
        start_utc = to_utc_naive(start_time, timezone) if start_time.tzinfo else start_time
        end_utc = to_utc_naive(end_time, timezone) if end_time.tzinfo else end_time

        conditions = [
            Calendar.owner_id == owner_id,
            Event.start_time < end_utc,  # Event starts before our end
            Event.end_time > start_utc,   # Event ends after our start
        ]

        if exclude_event_id:
            conditions.append(Event.id != exclude_event_id)

        result = await self.session.execute(
            select(Event)
            .join(Calendar)
            .where(and_(*conditions))
            .order_by(Event.start_time)
        )

        return list(result.scalars().all())

    async def check_conflicts_for_event(
        self,
        event: Event,
        owner_id: str,
        timezone: str = "UTC"
    ) -> list[Event]:
        """Check for conflicts with an existing event."""
        return await self.find_conflicts(
            owner_id=owner_id,
            start_time=event.start_time,
            end_time=event.end_time,
            exclude_event_id=event.id,
            timezone=timezone
        )

    async def get_busy_times(
        self,
        owner_id: str,
        date: datetime,
        timezone: str = "UTC"
    ) -> list[tuple[datetime, datetime]]:
        """
        Get all busy time slots for a day.

        Returns:
            List of (start, end) tuples for busy periods
        """
        events = await self.get_events_for_day(owner_id, date, timezone)

        # Sort and merge overlapping time slots
        if not events:
            return []

        busy = []
        for event in sorted(events, key=lambda e: e.start_time):
            if not busy or event.start_time > busy[-1][1]:
                # No overlap, add new slot
                busy.append((event.start_time, event.end_time))
            else:
                # Merge with previous slot
                busy[-1] = (busy[-1][0], max(busy[-1][1], event.end_time))

        return busy

    async def find_free_slots(
        self,
        owner_id: str,
        date: datetime,
        duration_minutes: int = 60,
        start_hour: int = 9,
        end_hour: int = 17,
        timezone: str = "UTC"
    ) -> list[tuple[datetime, datetime]]:
        """
        Find available time slots on a given day.

        Args:
            owner_id: User ID
            date: The date to check
            duration_minutes: Minimum duration needed
            start_hour: Start of working hours
            end_hour: End of working hours
            timezone: Timezone

        Returns:
            List of (start, end) tuples for free slots
        """
        from .timezone_utils import from_utc, get_timezone

        busy_times = await self.get_busy_times(owner_id, date, timezone)
        tz = get_timezone(timezone)

        # Create working hours bounds
        local_date = from_utc(date, timezone).date() if date.tzinfo else date.date()
        day_start = tz.localize(datetime(local_date.year, local_date.month, local_date.day, start_hour, 0))
        day_end = tz.localize(datetime(local_date.year, local_date.month, local_date.day, end_hour, 0))

        # Convert to UTC for comparison
        day_start_utc = to_utc_naive(day_start, timezone)
        day_end_utc = to_utc_naive(day_end, timezone)

        free_slots = []
        current_start = day_start_utc

        for busy_start, busy_end in busy_times:
            # Skip if busy time is outside working hours
            if busy_end <= day_start_utc or busy_start >= day_end_utc:
                continue

            # Clamp to working hours
            busy_start = max(busy_start, day_start_utc)
            busy_end = min(busy_end, day_end_utc)

            # Check gap before this busy slot
            if busy_start > current_start:
                gap_minutes = (busy_start - current_start).total_seconds() / 60
                if gap_minutes >= duration_minutes:
                    free_slots.append((current_start, busy_start))

            current_start = max(current_start, busy_end)

        # Check remaining time after last busy slot
        if current_start < day_end_utc:
            gap_minutes = (day_end_utc - current_start).total_seconds() / 60
            if gap_minutes >= duration_minutes:
                free_slots.append((current_start, day_end_utc))

        return free_slots

    # =========================================================================
    # REMINDERS
    # =========================================================================

    async def _create_reminder(
        self,
        event: Event,
        minutes_before: int = 15
    ) -> Reminder:
        """Create a reminder for an event."""
        remind_at = event.start_time - timedelta(minutes=minutes_before)

        reminder = Reminder(
            id=str(uuid4()),
            event_id=event.id,
            remind_at=remind_at,
            minutes_before=minutes_before,
            user_id=event.created_by,
        )
        self.session.add(reminder)
        await self.session.flush()
        return reminder

    async def get_pending_reminders(
        self,
        before: datetime
    ) -> list[tuple[Reminder, Event]]:
        """Get unsent reminders due before the given time."""
        result = await self.session.execute(
            select(Reminder, Event)
            .join(Event, Reminder.event_id == Event.id)
            .where(
                and_(
                    Reminder.sent == False,
                    Reminder.remind_at <= before
                )
            )
            .order_by(Reminder.remind_at)
        )
        return list(result.all())

    async def mark_reminder_sent(self, reminder_id: str) -> None:
        """Mark a reminder as sent."""
        result = await self.session.execute(
            select(Reminder).where(Reminder.id == reminder_id)
        )
        reminder = result.scalar_one_or_none()
        if reminder:
            reminder.sent = True
            reminder.sent_at = now_utc_naive()
            await self.session.flush()

    async def snooze_reminder(
        self,
        event_id: str,
        snooze_minutes: int,
        user_id: Optional[str] = None,
        channel_id: Optional[str] = None
    ) -> Optional[Reminder]:
        """
        Create a new reminder for an event (used for snoozing).

        Args:
            event_id: The event to remind about
            snooze_minutes: How many minutes from now to remind
            user_id: Discord user ID to mention
            channel_id: Channel to send reminder to

        Returns:
            The new Reminder, or None if event not found
        """
        # Get the event
        event = await self.get_event(event_id)
        if not event:
            return None

        # Create reminder for X minutes from now
        remind_at = now_utc_naive() + timedelta(minutes=snooze_minutes)

        reminder = Reminder(
            id=str(uuid4()),
            event_id=event_id,
            remind_at=remind_at,
            minutes_before=0,  # Snoozed reminder, not before event
            user_id=user_id,
            channel_id=channel_id,
        )
        self.session.add(reminder)
        await self.session.flush()

        logger.info(f"Created snoozed reminder for event {event_id}, will fire in {snooze_minutes} minutes")
        return reminder
