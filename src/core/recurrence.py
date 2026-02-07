"""
Recurrence Engine - Handles recurring event logic.
Implements RFC 5545 RRULE support.
"""

import re
import logging
from datetime import datetime, timedelta
from typing import Optional, Any
from copy import copy

from dateutil.rrule import (
    rrulestr,
    DAILY,
    WEEKLY,
    MONTHLY,
    YEARLY,
    MO, TU, WE, TH, FR, SA, SU,
)
from dateutil.parser import parse as parse_date

logger = logging.getLogger(__name__)

# Day name mappings
DAY_MAPPINGS = {
    # English
    'mon': 'MO', 'monday': 'MO',
    'tue': 'TU', 'tuesday': 'TU',
    'wed': 'WE', 'wednesday': 'WE',
    'thu': 'TH', 'thursday': 'TH',
    'fri': 'FR', 'friday': 'FR',
    'sat': 'SA', 'saturday': 'SA',
    'sun': 'SU', 'sunday': 'SU',
    # Dutch
    'ma': 'MO', 'maandag': 'MO',
    'di': 'TU', 'dinsdag': 'TU',
    'wo': 'WE', 'woensdag': 'WE',
    'do': 'TH', 'donderdag': 'TH',
    'vr': 'FR', 'vrijdag': 'FR',
    'za': 'SA', 'zaterdag': 'SA',
    'zo': 'SU', 'zondag': 'SU',
}

FREQ_MAPPINGS = {
    'daily': 'DAILY', 'd': 'DAILY', 'dag': 'DAILY', 'dagelijks': 'DAILY',
    'weekly': 'WEEKLY', 'w': 'WEEKLY', 'week': 'WEEKLY', 'wekelijks': 'WEEKLY',
    'monthly': 'MONTHLY', 'm': 'MONTHLY', 'maand': 'MONTHLY', 'maandelijks': 'MONTHLY',
    'yearly': 'YEARLY', 'y': 'YEARLY', 'jaar': 'YEARLY', 'jaarlijks': 'YEARLY',
}


class RecurrenceEngine:
    """Engine for handling recurring events."""

    def parse_recurrence(
        self,
        repeat_str: str,
        until_str: Optional[str] = None,
        count: Optional[int] = None
    ) -> Optional[dict[str, Any]]:
        """
        Parse recurrence string into RRULE components.

        Supported formats:
          - weekly, daily, monthly, yearly
          - 2w (every 2 weeks), 3d (every 3 days)
          - weekly@mon,wed,fri (specific days)

        Returns dict with: freq, interval, byday, until, count
        """
        repeat_str = repeat_str.lower().strip()

        result = {
            'freq': None,
            'interval': 1,
            'byday': None,
            'until': None,
            'count': None,
        }

        # Check for @days suffix
        days_part = None
        if '@' in repeat_str:
            repeat_str, days_part = repeat_str.split('@', 1)

        # Try "2w", "3d" format
        match = re.match(r'^(\d+)([dwmy])$', repeat_str)
        if match:
            result['interval'] = int(match.group(1))
            abbrev = match.group(2)
            result['freq'] = FREQ_MAPPINGS.get(abbrev)
        else:
            result['freq'] = FREQ_MAPPINGS.get(repeat_str)

        if not result['freq']:
            return None

        # Parse days
        if days_part:
            days = []
            for day in days_part.split(','):
                day = day.strip().lower()
                if day in DAY_MAPPINGS:
                    days.append(DAY_MAPPINGS[day])
            if days:
                result['byday'] = days

        # Parse until date
        if until_str:
            try:
                until_date = parse_date(until_str)
                result['until'] = until_date.strftime('%Y%m%d') + 'T235959Z'
            except (ValueError, TypeError):
                pass

        # Set count
        if count and count > 0:
            result['count'] = count

        return result

    def build_rrule(self, recurrence: dict[str, Any]) -> Optional[str]:
        """
        Build RFC 5545 RRULE string from components.

        Example: RRULE:FREQ=WEEKLY;BYDAY=MO,WE,FR;INTERVAL=2
        """
        if not recurrence or not recurrence.get('freq'):
            return None

        parts = [f"FREQ={recurrence['freq']}"]

        if recurrence.get('interval', 1) > 1:
            parts.append(f"INTERVAL={recurrence['interval']}")

        if recurrence.get('byday'):
            parts.append(f"BYDAY={','.join(recurrence['byday'])}")

        if recurrence.get('until'):
            parts.append(f"UNTIL={recurrence['until']}")
        elif recurrence.get('count'):
            parts.append(f"COUNT={recurrence['count']}")

        return 'RRULE:' + ';'.join(parts)

    def parse_rrule(self, rrule_str: str) -> dict[str, Any]:
        """Parse an RRULE string into components."""
        result = {
            'freq': None,
            'interval': 1,
            'byday': None,
            'until': None,
            'count': None,
        }

        # Remove prefix if present
        if rrule_str.startswith('RRULE:'):
            rrule_str = rrule_str[6:]

        for part in rrule_str.split(';'):
            if '=' not in part:
                continue
            key, value = part.split('=', 1)
            key = key.upper()

            if key == 'FREQ':
                result['freq'] = value
            elif key == 'INTERVAL':
                result['interval'] = int(value)
            elif key == 'BYDAY':
                result['byday'] = value.split(',')
            elif key == 'UNTIL':
                result['until'] = value
            elif key == 'COUNT':
                result['count'] = int(value)

        return result

    def describe_recurrence(
        self,
        recurrence: dict[str, Any],
        language: str = 'nl'
    ) -> str:
        """Generate human-readable description of recurrence."""
        if not recurrence or not recurrence.get('freq'):
            return ""

        if language == 'nl':
            return self._describe_nl(recurrence)
        return self._describe_en(recurrence)

    def _describe_nl(self, recurrence: dict[str, Any]) -> str:
        """Dutch description."""
        freq_names = {
            'DAILY': 'dagelijks',
            'WEEKLY': 'wekelijks',
            'MONTHLY': 'maandelijks',
            'YEARLY': 'jaarlijks',
        }

        day_names = {
            'MO': 'ma', 'TU': 'di', 'WE': 'wo', 'TH': 'do',
            'FR': 'vr', 'SA': 'za', 'SU': 'zo',
        }

        interval = recurrence.get('interval', 1)
        freq = recurrence.get('freq')

        if interval == 1:
            desc = freq_names.get(freq, freq.lower())
        else:
            freq_units = {
                'DAILY': 'dagen',
                'WEEKLY': 'weken',
                'MONTHLY': 'maanden',
                'YEARLY': 'jaar',
            }
            desc = f"elke {interval} {freq_units.get(freq, '')}"

        if recurrence.get('byday'):
            days = [day_names.get(d, d) for d in recurrence['byday']]
            desc += f" op {', '.join(days)}"

        if recurrence.get('until'):
            until = recurrence['until'][:8]
            until_formatted = f"{until[:4]}-{until[4:6]}-{until[6:8]}"
            desc += f" tot {until_formatted}"
        elif recurrence.get('count'):
            desc += f" ({recurrence['count']}x)"

        return desc

    def _describe_en(self, recurrence: dict[str, Any]) -> str:
        """English description."""
        freq_names = {
            'DAILY': 'daily',
            'WEEKLY': 'weekly',
            'MONTHLY': 'monthly',
            'YEARLY': 'yearly',
        }

        day_names = {
            'MO': 'Mon', 'TU': 'Tue', 'WE': 'Wed', 'TH': 'Thu',
            'FR': 'Fri', 'SA': 'Sat', 'SU': 'Sun',
        }

        interval = recurrence.get('interval', 1)
        freq = recurrence.get('freq')

        if interval == 1:
            desc = freq_names.get(freq, freq.lower())
        else:
            freq_units = {
                'DAILY': 'days',
                'WEEKLY': 'weeks',
                'MONTHLY': 'months',
                'YEARLY': 'years',
            }
            desc = f"every {interval} {freq_units.get(freq, '')}"

        if recurrence.get('byday'):
            days = [day_names.get(d, d) for d in recurrence['byday']]
            desc += f" on {', '.join(days)}"

        if recurrence.get('until'):
            until = recurrence['until'][:8]
            until_formatted = f"{until[:4]}-{until[4:6]}-{until[6:8]}"
            desc += f" until {until_formatted}"
        elif recurrence.get('count'):
            desc += f" ({recurrence['count']} times)"

        return desc


def expand_recurring_event(
    event: Any,  # Event model
    start: datetime,
    end: datetime,
    timezone: str = "UTC",
    max_instances: int = 100
) -> list[Any]:
    """
    Expand a recurring event into individual instances.

    Args:
        event: The parent recurring event
        start: Start of range to expand
        end: End of range to expand
        timezone: Timezone for expansion
        max_instances: Maximum instances to return

    Returns:
        List of event instances (copies of parent with adjusted times)
    """
    if not event.rrule:
        return []

    try:
        # Build RRULE with DTSTART
        dtstart = event.start_time
        rrule_str = event.rrule
        if not rrule_str.startswith('RRULE:'):
            rrule_str = 'RRULE:' + rrule_str

        # Parse RRULE
        rule = rrulestr(
            rrule_str.replace('RRULE:', ''),
            dtstart=dtstart
        )

        # Get occurrences in range
        instances = []
        duration = event.end_time - event.start_time

        for i, occurrence in enumerate(rule):
            if i >= max_instances:
                break

            # Check if occurrence is in range
            if occurrence > end:
                break
            if occurrence >= start:
                # Create instance copy
                instance = _create_instance(event, occurrence, duration)
                instances.append(instance)

        return instances

    except Exception as e:
        logger.warning(f"Failed to expand recurring event {event.id}: {e}")
        return []


def _create_instance(event: Any, start_time: datetime, duration: timedelta) -> Any:
    """Create a copy of an event for a recurring instance."""
    # Create a simple object to hold instance data
    class EventInstance:
        """Represents a single instance of a recurring event."""
        pass

    instance = EventInstance()

    # Copy all relevant attributes
    instance.id = f"{event.id}_{start_time.strftime('%Y%m%d%H%M%S')}"
    instance.calendar_id = event.calendar_id
    instance.title = event.title
    instance.description = event.description
    instance.location = event.location
    instance.start_time = start_time
    instance.end_time = start_time + duration
    instance.all_day = event.all_day
    instance.timezone = event.timezone
    instance.rrule = event.rrule
    instance.recurrence_id = event.id  # Link to parent
    instance.is_exception = False
    instance.original_start = None
    instance.tags = event.tags
    instance.meta = event.meta
    instance.color = event.color
    instance.category_id = getattr(event, 'category_id', None)
    instance.source = event.source
    instance.ical_uid = getattr(event, 'ical_uid', None)
    instance.ical_source_id = getattr(event, 'ical_source_id', None)
    instance.created_by = event.created_by
    instance.reminder_sent = False
    instance.created_at = getattr(event, 'created_at', None)
    instance.updated_at = getattr(event, 'updated_at', None)
    instance.is_instance = True  # Mark as generated instance

    return instance
