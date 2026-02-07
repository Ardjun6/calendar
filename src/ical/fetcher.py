"""
iCal Fetcher and Parser.
Handles fetching and parsing external iCal feeds.
"""

import logging
from datetime import datetime, timedelta, timezone
from typing import Optional, Any
from uuid import uuid4

import httpx
from icalendar import Calendar as ICalCalendar
from icalendar import Event as ICalEvent

from sqlalchemy import select

from src.database.models import Event, ICalSource, Calendar
from src.core.timezone_utils import to_utc

logger = logging.getLogger(__name__)


def utc_naive(dt: datetime) -> datetime:
    """
    Ensure a datetime is UTC and tz-naive (tzinfo=None).
    Required because DB columns are TIMESTAMP WITHOUT TIME ZONE.
    """
    if dt.tzinfo is not None:
        return dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def now_utc_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class ICalFetcher:
    """Fetches and parses iCal feeds."""

    def __init__(self, timeout: int = 30):
        self.timeout = timeout

    async def fetch_feed(self, url: str) -> Optional[str]:
        """Fetch an iCal feed from a URL."""
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.get(
                    url,
                    follow_redirects=True,
                    headers={
                        "User-Agent": "CalendarBot/1.0",
                        "Accept": "text/calendar, application/ics",
                    },
                )
                response.raise_for_status()
                return response.text
        except httpx.TimeoutException:
            logger.error("Timeout fetching iCal feed: %s", url)
            return None
        except httpx.HTTPError as e:
            logger.error("HTTP error fetching iCal feed: %s", e)
            return None
        except Exception as e:
            logger.error("Error fetching iCal feed: %s", e)
            return None

    def parse_feed(
        self,
        ical_content: str,
        source_name: str = "iCal",
        lookahead_days: int = 90,
        timezone: str = "UTC",
    ) -> list[dict[str, Any]]:
        """Parse iCal content into a list of event dicts (DB-safe)."""
        try:
            cal = ICalCalendar.from_ical(ical_content)
        except Exception as e:
            logger.error("Failed to parse iCal content: %s", e)
            return []

        events: list[dict[str, Any]] = []

        # Use naive UTC for comparisons (consistent with what we store)
        now = now_utc_naive()
        max_date = now + timedelta(days=lookahead_days)

        for component in cal.walk():
            if component.name != "VEVENT":
                continue

            try:
                event_data = self._parse_vevent(
                    component, source_name, now, max_date, timezone
                )
                if event_data:
                    events.append(event_data)
            except Exception as e:
                summary = component.get("SUMMARY", "Unknown")
                logger.warning("Failed to parse event '%s': %s", summary, e)

        return events

    def _parse_vevent(
        self,
        vevent: ICalEvent,
        source_name: str,
        min_date: datetime,
        max_date: datetime,
        timezone: str,
    ) -> Optional[dict[str, Any]]:
        """Parse a VEVENT component into an event dictionary (DB-safe)."""
        summary = str(vevent.get("SUMMARY", "Untitled"))
        description = str(vevent.get("DESCRIPTION", "")) if vevent.get("DESCRIPTION") else None
        location = str(vevent.get("LOCATION", "")) if vevent.get("LOCATION") else None
        uid = str(vevent.get("UID", ""))

        dtstart = vevent.get("DTSTART")
        if not dtstart:
            return None

        start_dt = dtstart.dt
        all_day = not hasattr(start_dt, "hour")

        if all_day:
            start_time = datetime(start_dt.year, start_dt.month, start_dt.day, 0, 0, 0)
        else:
            start_time = start_dt  # might be tz-aware depending on feed

        # Convert to UTC using your helper, then force tz-naive for DB
        start_utc = utc_naive(to_utc(start_time, timezone))

        # Filter by date range (all naive UTC now)
        if start_utc < min_date or start_utc > max_date:
            return None

        dtend = vevent.get("DTEND")
        if dtend:
            end_dt = dtend.dt
            if all_day:
                end_time = datetime(end_dt.year, end_dt.month, end_dt.day, 0, 0, 0)
            else:
                end_time = end_dt
            end_utc = utc_naive(to_utc(end_time, timezone))
        else:
            end_utc = start_utc + (timedelta(days=1) if all_day else timedelta(hours=1))

        rrule = None
        rrule_prop = vevent.get("RRULE")
        if rrule_prop:
            rrule = "RRULE:" + rrule_prop.to_ical().decode("utf-8")

        if description:
            description = description.replace("\\n", "\n").replace("\\,", ",")

        return {
            "title": f"[{source_name}] {summary}",
            "description": description,
            "location": location,
            "start_time": start_utc,   # tz-naive UTC
            "end_time": end_utc,       # tz-naive UTC
            "all_day": all_day,
            "timezone": timezone,
            "rrule": rrule,
            "ical_uid": uid,
            "source": "ical",
        }


class ICalSyncService:
    """Service for syncing iCal feeds."""

    def __init__(self, session, fetcher: Optional[ICalFetcher] = None):
        self.session = session
        self.fetcher = fetcher or ICalFetcher()

    async def _get_calendar_timezone(self, calendar_id: str) -> str:
        """Get calendar timezone without lazy-loading relationships."""
        result = await self.session.execute(
            select(Calendar).where(Calendar.id == calendar_id)
        )
        cal = result.scalar_one_or_none()
        return cal.timezone if cal and cal.timezone else "UTC"

    async def sync_source(
        self,
        source: ICalSource,
        lookahead_days: int = 90,
    ) -> dict[str, Any]:
        """Sync a single iCal source."""
        logger.info("Syncing iCal source: %s (%s)", source.name, source.url)

        content = await self.fetcher.fetch_feed(source.url)

        if content is None:
            source.last_sync = now_utc_naive()
            source.last_sync_status = "error"
            source.last_sync_error = "Failed to fetch feed"
            source.updated_at = now_utc_naive()
            await self.session.flush()
            return {"error": "Failed to fetch feed"}

        tz = await self._get_calendar_timezone(source.calendar_id)

        events_data = self.fetcher.parse_feed(
            content,
            source_name=source.name,
            lookahead_days=lookahead_days,
            timezone=tz,
        )

        created = 0
        updated = 0
        unchanged = 0

        result = await self.session.execute(
            select(Event).where(Event.ical_source_id == source.id)
        )
        existing_events = {e.ical_uid: e for e in result.scalars().all()}

        seen_uids: set[str] = set()

        for event_data in events_data:
            uid = event_data.get("ical_uid", "")
            seen_uids.add(uid)

            if uid in existing_events:
                existing = existing_events[uid]
                if self._event_changed(existing, event_data):
                    for key, value in event_data.items():
                        if hasattr(existing, key):
                            setattr(existing, key, value)
                    existing.updated_at = now_utc_naive()
                    updated += 1
                else:
                    unchanged += 1
            else:
                # Ensure DB timestamps are naive if you set them here
                event = Event(
                    id=str(uuid4()),
                    calendar_id=source.calendar_id,
                    ical_source_id=source.id,
                    **event_data,
                )
                # Optional: if your model doesn't default created_at/updated_at, set them:
                if hasattr(event, "created_at") and event.created_at is None:
                    event.created_at = now_utc_naive()
                if hasattr(event, "updated_at") and event.updated_at is None:
                    event.updated_at = now_utc_naive()

                self.session.add(event)
                created += 1

        deleted = 0
        for uid, event in existing_events.items():
            if uid not in seen_uids:
                await self.session.delete(event)
                deleted += 1

        source.last_sync = now_utc_naive()
        source.last_sync_status = "success"
        source.last_sync_error = None
        source.events_count = len(events_data)
        source.updated_at = now_utc_naive()

        await self.session.flush()

        logger.info(
            "Sync complete for %s: %s created, %s updated, %s deleted",
            source.name,
            created,
            updated,
            deleted,
        )

        return {
            "created": created,
            "updated": updated,
            "deleted": deleted,
            "unchanged": unchanged,
            "total": len(events_data),
        }

    def _event_changed(self, existing: Event, new_data: dict) -> bool:
        for key in ["title", "description", "location", "start_time", "end_time"]:
            if getattr(existing, key, None) != new_data.get(key):
                return True
        return False

    async def sync_all_sources(
        self,
        owner_id: Optional[str] = None,
        lookahead_days: int = 90,
    ) -> dict[str, Any]:
        """Sync all enabled iCal sources."""
        query = select(ICalSource).where(ICalSource.enabled.is_(True))
        if owner_id:
            query = query.join(Calendar).where(Calendar.owner_id == owner_id)

        result = await self.session.execute(query)
        sources = list(result.scalars().all())

        total_results = {
            "sources": 0,
            "created": 0,
            "updated": 0,
            "deleted": 0,
            "errors": 0,
        }

        for source in sources:
            res = await self.sync_source(source, lookahead_days)
            total_results["sources"] += 1

            if "error" in res:
                total_results["errors"] += 1
            else:
                total_results["created"] += res.get("created", 0)
                total_results["updated"] += res.get("updated", 0)
                total_results["deleted"] += res.get("deleted", 0)

        return total_results
