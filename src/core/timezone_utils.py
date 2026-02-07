"""
Timezone utilities for the Calendar Application.
Handles conversion between timezones and UTC storage.

IMPORTANT: The database uses TIMESTAMP WITHOUT TIME ZONE columns,
so all stored datetimes must be naive UTC (tzinfo=None).
Use to_utc_naive() for database storage.
"""

import logging
from datetime import datetime, timedelta, date, timezone
from typing import Optional, Tuple
import re

import pytz
from dateutil.parser import parse as dateutil_parse

logger = logging.getLogger(__name__)


def utc_naive(dt: datetime) -> datetime:
    """
    Ensure a datetime is UTC and tz-naive (tzinfo=None).
    Required because DB columns are TIMESTAMP WITHOUT TIME ZONE.

    Args:
        dt: Any datetime (naive or aware)

    Returns:
        Naive datetime in UTC
    """
    if dt is None:
        return None
    if dt.tzinfo is not None:
        return dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def now_utc_naive() -> datetime:
    """Get current UTC time as naive datetime (for database storage)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def to_utc_naive(dt: datetime, tz_name: str = "UTC") -> datetime:
    """
    Convert a datetime to naive UTC for database storage.

    Args:
        dt: The datetime to convert (may be naive or aware)
        tz_name: The source timezone (if dt is naive)

    Returns:
        Naive UTC datetime (tzinfo=None) suitable for database storage
    """
    if dt is None:
        return None

    tz = get_timezone(tz_name)

    # If datetime is naive, localize it first
    if dt.tzinfo is None:
        dt = tz.localize(dt)

    # Convert to UTC and strip timezone info for database
    return dt.astimezone(pytz.UTC).replace(tzinfo=None)


def get_timezone(tz_name: str) -> pytz.BaseTzInfo:
    """Get a timezone object by name."""
    try:
        return pytz.timezone(tz_name)
    except pytz.UnknownTimeZoneError:
        logger.warning(f"Unknown timezone '{tz_name}', defaulting to UTC")
        return pytz.UTC


def to_utc(dt: datetime, timezone: str = "UTC") -> datetime:
    """
    Convert a datetime to UTC.

    Args:
        dt: The datetime to convert (may be naive or aware)
        timezone: The source timezone (if dt is naive)

    Returns:
        UTC datetime (aware)
    """
    if dt is None:
        return None

    tz = get_timezone(timezone)

    # If datetime is naive, localize it first
    if dt.tzinfo is None:
        dt = tz.localize(dt)

    # Convert to UTC
    return dt.astimezone(pytz.UTC)


def from_utc(dt: datetime, timezone: str = "UTC") -> datetime:
    """
    Convert a UTC datetime to a specific timezone.

    Args:
        dt: The UTC datetime
        timezone: The target timezone

    Returns:
        Datetime in the target timezone (aware)
    """
    if dt is None:
        return None

    # Ensure UTC
    if dt.tzinfo is None:
        dt = pytz.UTC.localize(dt)

    tz = get_timezone(timezone)
    return dt.astimezone(tz)


def now_utc() -> datetime:
    """Get current time in UTC."""
    return datetime.now(pytz.UTC)


def now_in_timezone(timezone: str = "UTC") -> datetime:
    """Get current time in a specific timezone."""
    tz = get_timezone(timezone)
    return datetime.now(tz)


def parse_datetime(
    date_str: str,
    time_str: Optional[str] = None,
    timezone: str = "UTC"
) -> Optional[datetime]:
    """
    Parse date and optional time strings into a datetime.

    Supports multiple formats:
      - YYYY-MM-DD
      - DD-MM-YYYY
      - DD-MM
      - today, tomorrow, morgen, etc.
      - Weekday names (English and Dutch)

    Time formats:
      - HH:MM
      - HH.MM
      - HHuMM (e.g., 9u30)
    """
    today = now_in_timezone(timezone)
    date_str = date_str.lower().strip()

    # Keywords
    if date_str in ['today', 'vandaag']:
        parsed_date = today.date()
    elif date_str in ['tomorrow', 'morgen']:
        parsed_date = (today + timedelta(days=1)).date()
    elif date_str in ['overmorgen']:
        parsed_date = (today + timedelta(days=2)).date()
    else:
        # Try weekday names
        weekdays = {
            'monday': 0, 'maandag': 0, 'ma': 0,
            'tuesday': 1, 'dinsdag': 1, 'di': 1,
            'wednesday': 2, 'woensdag': 2, 'wo': 2,
            'thursday': 3, 'donderdag': 3, 'do': 3,
            'friday': 4, 'vrijdag': 4, 'vr': 4,
            'saturday': 5, 'zaterdag': 5, 'za': 5,
            'sunday': 6, 'zondag': 6, 'zo': 6,
        }

        if date_str in weekdays:
            target_day = weekdays[date_str]
            current_day = today.weekday()
            days_ahead = target_day - current_day
            if days_ahead <= 0:
                days_ahead += 7
            parsed_date = (today + timedelta(days=days_ahead)).date()
        else:
            # Try various date formats
            parsed_date = _parse_date_string(date_str, today)

    if parsed_date is None:
        return None

    # Parse time if provided
    if time_str:
        parsed_time = _parse_time_string(time_str)
        if parsed_time is None:
            return None
        hour, minute = parsed_time
    else:
        hour, minute = 0, 0

    # Combine date and time
    tz = get_timezone(timezone)
    return tz.localize(datetime(
        parsed_date.year, parsed_date.month, parsed_date.day,
        hour, minute
    ))


def _parse_date_string(date_str: str, today: datetime) -> Optional[date]:
    """Parse a date string into a date object."""
    # Try YYYY-MM-DD
    try:
        dt = datetime.strptime(date_str, '%Y-%m-%d')
        return dt.date()
    except ValueError:
        pass

    # Try DD-MM-YYYY
    try:
        dt = datetime.strptime(date_str, '%d-%m-%Y')
        return dt.date()
    except ValueError:
        pass

    # Try DD-MM (assume current year)
    try:
        dt = datetime.strptime(f"{date_str}-{today.year}", '%d-%m-%Y')
        if dt.date() < today.date():
            dt = dt.replace(year=today.year + 1)
        return dt.date()
    except ValueError:
        pass

    # Try dateutil parser as fallback
    try:
        dt = dateutil_parse(date_str, dayfirst=True)
        return dt.date()
    except (ValueError, TypeError):
        pass

    return None


def _parse_time_string(time_str: str) -> Optional[Tuple[int, int]]:
    """Parse a time string into (hour, minute) tuple."""
    time_str = time_str.lower().strip()
    time_str = re.sub(r'\s*uur$', '', time_str)

    # Try HH:MM
    match = re.match(r'^(\d{1,2}):(\d{2})$', time_str)
    if match:
        h, m = int(match.group(1)), int(match.group(2))
        if 0 <= h < 24 and 0 <= m < 60:
            return (h, m)

    # Try HH.MM
    match = re.match(r'^(\d{1,2})\.(\d{2})$', time_str)
    if match:
        h, m = int(match.group(1)), int(match.group(2))
        if 0 <= h < 24 and 0 <= m < 60:
            return (h, m)

    # Try HHuMM (Dutch format)
    match = re.match(r'^(\d{1,2})u(\d{2})?$', time_str)
    if match:
        h = int(match.group(1))
        m = int(match.group(2) or 0)
        if 0 <= h < 24 and 0 <= m < 60:
            return (h, m)

    # Try just hour
    match = re.match(r'^(\d{1,2})$', time_str)
    if match:
        h = int(match.group(1))
        if 0 <= h < 24:
            return (h, 0)

    return None


def parse_duration(duration_str: str) -> Optional[int]:
    """
    Parse a duration string into minutes.

    Supports:
      - 60m, 60min
      - 1h, 1u, 1uur
      - 1h30m, 1u30m
      - 1.5h
    """
    duration_str = duration_str.lower().strip()

    # Combined format: 1h30m, 1u30m
    match = re.match(r'^(\d+)[hu](\d+)m?$', duration_str)
    if match:
        hours = int(match.group(1))
        minutes = int(match.group(2))
        return hours * 60 + minutes

    # Decimal hours: 1.5h
    match = re.match(r'^(\d+(?:\.\d+)?)[hu]$', duration_str)
    if match:
        hours = float(match.group(1))
        return int(hours * 60)

    # Just minutes: 60m
    match = re.match(r'^(\d+)m(?:in)?$', duration_str)
    if match:
        return int(match.group(1))

    # Just hours
    match = re.match(r'^(\d+)(?:h|u|uur)$', duration_str)
    if match:
        return int(match.group(1)) * 60

    # Just a number (assume minutes)
    match = re.match(r'^(\d+)$', duration_str)
    if match:
        return int(match.group(1))

    return None


def get_day_bounds(
    dt: datetime,
    timezone: str = "UTC"
) -> Tuple[datetime, datetime]:
    """
    Get the start and end of a day in naive UTC.

    Returns:
        Tuple of (start_utc, end_utc) - both naive UTC datetimes
    """
    tz = get_timezone(timezone)

    if dt.tzinfo is None:
        dt = tz.localize(dt)
    else:
        dt = dt.astimezone(tz)

    # Start of day in local timezone
    start_local = tz.localize(datetime(dt.year, dt.month, dt.day, 0, 0, 0))
    end_local = start_local + timedelta(days=1)

    # Return naive UTC for database queries
    return (to_utc_naive(start_local, timezone), to_utc_naive(end_local, timezone))


def get_week_bounds(
    dt: datetime,
    timezone: str = "UTC"
) -> Tuple[datetime, datetime]:
    """
    Get the start and end of a week in naive UTC.
    Week starts on Monday.

    Returns:
        Tuple of (start_utc, end_utc) - both naive UTC datetimes
    """
    tz = get_timezone(timezone)

    if dt.tzinfo is None:
        dt = tz.localize(dt)
    else:
        dt = dt.astimezone(tz)

    # Get Monday of this week
    days_since_monday = dt.weekday()
    monday = dt - timedelta(days=days_since_monday)

    start_local = tz.localize(datetime(
        monday.year, monday.month, monday.day, 0, 0, 0
    ))
    end_local = start_local + timedelta(days=7)

    # Return naive UTC for database queries
    return (to_utc_naive(start_local, timezone), to_utc_naive(end_local, timezone))


def format_datetime(
    dt: datetime,
    timezone: str = "UTC",
    include_date: bool = True,
    include_time: bool = True
) -> str:
    """Format a datetime for display."""
    if dt is None:
        return ""

    local_dt = from_utc(dt, timezone)

    parts = []
    if include_date:
        parts.append(local_dt.strftime('%Y-%m-%d'))
    if include_time:
        parts.append(local_dt.strftime('%H:%M'))

    return ' '.join(parts)


def format_time_range(
    start: datetime,
    end: datetime,
    timezone: str = "UTC",
    all_day: bool = False
) -> str:
    """Format a time range for display."""
    if all_day:
        return "Hele dag"

    start_local = from_utc(start, timezone)
    end_local = from_utc(end, timezone)

    return f"{start_local.strftime('%H:%M')}–{end_local.strftime('%H:%M')}"


# =============================================================================
# NATURAL LANGUAGE EVENT PARSING
# =============================================================================

class ParsedEvent:
    """Result of parsing a natural language event string."""
    def __init__(self):
        self.title: Optional[str] = None
        self.date: Optional[date] = None
        self.time: Optional[Tuple[int, int]] = None  # (hour, minute)
        self.duration_minutes: Optional[int] = None
        self.recurrence: Optional[str] = None
        self.notes: Optional[str] = None

    def is_complete(self) -> bool:
        """Check if we have enough info to create an event."""
        return self.title is not None and self.date is not None

    def get_missing(self) -> list[str]:
        """Get list of missing required fields."""
        missing = []
        if not self.title:
            missing.append("titel")
        if not self.date:
            missing.append("datum")
        return missing


def parse_natural_event(
    text: str,
    timezone: str = "UTC",
    default_duration: int = 60
) -> ParsedEvent:
    """
    Parse a natural language event description.

    Supports formats like:
      - "meeting tomorrow at 3pm for 2 hours"
      - "tandarts vrijdag 14:30 1u30m"
      - "lunch met Jan maandag 12:00"
      - "weekly standup ma 9:00 30m weekly"
      - "verjaardag 15-03 hele dag"

    Args:
        text: Natural language event description
        timezone: Timezone for date interpretation
        default_duration: Default duration in minutes if not specified

    Returns:
        ParsedEvent with extracted components
    """
    result = ParsedEvent()
    text = text.strip()
    original_text = text
    today = now_in_timezone(timezone)

    # Tokens we'll remove from title
    consumed_spans = []

    # --- Extract duration ---
    duration_patterns = [
        # "for 2 hours", "voor 2 uur"
        (r'\b(?:for|voor)\s+(\d+(?:\.\d+)?)\s*(?:hours?|uur|u)\b', lambda m: int(float(m.group(1)) * 60)),
        (r'\b(?:for|voor)\s+(\d+)\s*(?:minutes?|minuten?|min|m)\b', lambda m: int(m.group(1))),
        (r'\b(?:for|voor)\s+(\d+(?:\.\d+)?)\s*(?:hours?|uur|u)\s*(?:and|en)?\s*(\d+)\s*(?:minutes?|minuten?|min|m)?\b',
         lambda m: int(float(m.group(1)) * 60) + int(m.group(2))),
        # "2h30m", "1u30", "2 uur"
        (r'\b(\d+)[hu](\d+)m?\b', lambda m: int(m.group(1)) * 60 + int(m.group(2))),
        (r'\b(\d+(?:\.\d+)?)\s*(?:hours?|uur|u)\b', lambda m: int(float(m.group(1)) * 60)),
        (r'\b(\d+)\s*(?:minutes?|minuten?|min|m)\b', lambda m: int(m.group(1))),
        # "hele dag" / "all day"
        (r'\b(?:hele\s*dag|all\s*day)\b', lambda m: -1),  # -1 = all day marker
    ]

    for pattern, extractor in duration_patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            result.duration_minutes = extractor(match)
            consumed_spans.append((match.start(), match.end()))
            break

    # --- Extract time ---
    time_patterns = [
        # "at 3pm", "om 15:00", "at 3:30pm"
        (r'\b(?:at|om|@)\s*(\d{1,2})(?::(\d{2}))?\s*(am|pm|AM|PM)?\b', None),
        # "15:00", "9:30"
        (r'\b(\d{1,2}):(\d{2})\b', None),
        # "15.00", "9.30"
        (r'\b(\d{1,2})\.(\d{2})\b', None),
        # "3pm", "15u"
        (r'\b(\d{1,2})\s*(am|pm|AM|PM|u|uur)\b', None),
    ]

    for pattern, _ in time_patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            groups = match.groups()
            hour = int(groups[0])
            minute = int(groups[1]) if groups[1] else 0

            # Handle AM/PM
            if len(groups) > 2 and groups[2]:
                ampm = groups[2].lower()
                if ampm == 'pm' and hour < 12:
                    hour += 12
                elif ampm == 'am' and hour == 12:
                    hour = 0

            if 0 <= hour < 24 and 0 <= minute < 60:
                result.time = (hour, minute)
                consumed_spans.append((match.start(), match.end()))
                break

    # --- Extract recurrence ---
    recurrence_patterns = [
        (r'\b(daily|dagelijks|elke\s*dag)\b', 'daily'),
        (r'\b(weekly|wekelijks|elke\s*week)\b', 'weekly'),
        (r'\b(monthly|maandelijks|elke\s*maand)\b', 'monthly'),
        (r'\b(yearly|jaarlijks|elk\s*jaar)\b', 'yearly'),
        (r'\b(?:every|elke)\s*(\d+)\s*(?:days?|dagen?|d)\b', lambda m: f"{m.group(1)}d"),
        (r'\b(?:every|elke)\s*(\d+)\s*(?:weeks?|weken?|w)\b', lambda m: f"{m.group(1)}w"),
    ]

    for pattern, value in recurrence_patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            if callable(value):
                result.recurrence = value(match)
            else:
                result.recurrence = value
            consumed_spans.append((match.start(), match.end()))
            break

    # --- Extract date ---
    date_keywords = {
        'today': 0, 'vandaag': 0,
        'tomorrow': 1, 'morgen': 1,
        'overmorgen': 2,
        'yesterday': -1, 'gisteren': -1,
    }

    weekdays = {
        'monday': 0, 'maandag': 0, 'ma': 0,
        'tuesday': 1, 'dinsdag': 1, 'di': 1,
        'wednesday': 2, 'woensdag': 2, 'wo': 2,
        'thursday': 3, 'donderdag': 3, 'do': 3,
        'friday': 4, 'vrijdag': 4, 'vr': 4,
        'saturday': 5, 'zaterdag': 5, 'za': 5,
        'sunday': 6, 'zondag': 6, 'zo': 6,
    }

    # Check for relative dates
    for keyword, offset in date_keywords.items():
        match = re.search(r'\b' + keyword + r'\b', text, re.IGNORECASE)
        if match:
            result.date = (today + timedelta(days=offset)).date()
            consumed_spans.append((match.start(), match.end()))
            break

    # Check for weekday names
    if result.date is None:
        for day_name, day_num in weekdays.items():
            # Match standalone weekday or "next monday", "volgende maandag"
            pattern = r'\b(?:next|volgende|komende)?\s*' + day_name + r'\b'
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                current_day = today.weekday()
                days_ahead = day_num - current_day
                if days_ahead <= 0:
                    days_ahead += 7
                result.date = (today + timedelta(days=days_ahead)).date()
                consumed_spans.append((match.start(), match.end()))
                break

    # Check for explicit dates
    if result.date is None:
        date_patterns = [
            (r'\b(\d{1,2})[-/](\d{1,2})[-/](\d{4})\b', 'dmy4'),  # DD-MM-YYYY
            (r'\b(\d{4})[-/](\d{1,2})[-/](\d{1,2})\b', 'ymd'),   # YYYY-MM-DD
            (r'\b(\d{1,2})[-/](\d{1,2})\b', 'dm'),               # DD-MM
        ]

        for pattern, fmt in date_patterns:
            match = re.search(pattern, text)
            if match:
                try:
                    if fmt == 'dmy4':
                        d, m, y = int(match.group(1)), int(match.group(2)), int(match.group(3))
                    elif fmt == 'ymd':
                        y, m, d = int(match.group(1)), int(match.group(2)), int(match.group(3))
                    else:  # dm
                        d, m = int(match.group(1)), int(match.group(2))
                        y = today.year
                        # If date has passed, assume next year
                        if date(y, m, d) < today.date():
                            y += 1

                    result.date = date(y, m, d)
                    consumed_spans.append((match.start(), match.end()))
                    break
                except ValueError:
                    continue

    # --- Extract title (everything else) ---
    # Remove consumed spans and clean up
    consumed_spans.sort(reverse=True)
    title_text = text
    for start, end in consumed_spans:
        title_text = title_text[:start] + title_text[end:]

    # Clean up the title
    title_text = re.sub(r'\s+', ' ', title_text).strip()
    # Remove leading/trailing punctuation and common words
    title_text = re.sub(r'^[\s,.\-:]+|[\s,.\-:]+$', '', title_text)
    # Remove orphaned prepositions at start/end
    title_text = re.sub(r'^(?:at|on|om|op|voor|for|the|de|het)\s+', '', title_text, flags=re.IGNORECASE)
    title_text = re.sub(r'\s+(?:at|on|om|op)$', '', title_text, flags=re.IGNORECASE)

    if title_text:
        result.title = title_text

    # --- Set defaults ---
    if result.duration_minutes is None:
        result.duration_minutes = default_duration

    # If no date specified but we have a time, assume today (or tomorrow if time has passed)
    if result.date is None and result.time is not None:
        hour, minute = result.time
        if today.hour > hour or (today.hour == hour and today.minute >= minute):
            result.date = (today + timedelta(days=1)).date()
        else:
            result.date = today.date()

    return result


def parsed_event_to_datetime(
    parsed: ParsedEvent,
    timezone: str = "UTC"
) -> Optional[datetime]:
    """Convert a ParsedEvent to a datetime."""
    if parsed.date is None:
        return None

    hour, minute = parsed.time if parsed.time else (9, 0)  # Default to 9:00

    tz = get_timezone(timezone)
    return tz.localize(datetime(
        parsed.date.year, parsed.date.month, parsed.date.day,
        hour, minute
    ))


# =============================================================================
# SMART SEARCH PARSING
# =============================================================================

class ParsedSearch:
    """Result of parsing a search query."""
    def __init__(self):
        self.keywords: list[str] = []
        self.date_from: Optional[date] = None
        self.date_to: Optional[date] = None
        self.time_from: Optional[Tuple[int, int]] = None
        self.time_to: Optional[Tuple[int, int]] = None

    @property
    def has_date_filter(self) -> bool:
        return self.date_from is not None or self.date_to is not None

    @property
    def has_time_filter(self) -> bool:
        return self.time_from is not None or self.time_to is not None


def parse_smart_search(
    query: str,
    timezone: str = "UTC"
) -> ParsedSearch:
    """
    Parse a search query with date/time awareness.

    Supports formats like:
      - "meetings last week"
      - "tandarts deze maand"
      - "events tomorrow"
      - "lunch vorige week"
      - "calls between 9:00 and 17:00"

    Args:
        query: Search query
        timezone: Timezone for date interpretation

    Returns:
        ParsedSearch with keywords and optional date/time filters
    """
    result = ParsedSearch()
    query = query.strip()
    today = now_in_timezone(timezone)
    consumed_spans = []

    # --- Date range patterns ---
    date_range_patterns = [
        # "last week" / "vorige week"
        (r'\b(?:last|vorige|afgelopen)\s+(?:week|wk)\b',
         lambda: (today - timedelta(days=today.weekday() + 7), today - timedelta(days=today.weekday()))),
        # "this week" / "deze week"
        (r'\b(?:this|deze|huidige)\s+(?:week|wk)\b',
         lambda: (today - timedelta(days=today.weekday()), today - timedelta(days=today.weekday()) + timedelta(days=7))),
        # "next week" / "volgende week"
        (r'\b(?:next|volgende|komende)\s+(?:week|wk)\b',
         lambda: (today - timedelta(days=today.weekday()) + timedelta(days=7),
                  today - timedelta(days=today.weekday()) + timedelta(days=14))),
        # "last month" / "vorige maand"
        (r'\b(?:last|vorige|afgelopen)\s+(?:month|maand)\b',
         lambda: _get_month_range(today.year, today.month - 1 if today.month > 1 else 12,
                                  today.year if today.month > 1 else today.year - 1)),
        # "this month" / "deze maand"
        (r'\b(?:this|deze|huidige)\s+(?:month|maand)\b',
         lambda: _get_month_range(today.year, today.month, today.year)),
        # "next month" / "volgende maand"
        (r'\b(?:next|volgende|komende)\s+(?:month|maand)\b',
         lambda: _get_month_range(today.year if today.month < 12 else today.year + 1,
                                  today.month + 1 if today.month < 12 else 1,
                                  today.year if today.month < 12 else today.year + 1)),
        # "yesterday" / "gisteren"
        (r'\b(?:yesterday|gisteren)\b',
         lambda: ((today - timedelta(days=1)).date(), (today - timedelta(days=1)).date())),
        # "today" / "vandaag"
        (r'\b(?:today|vandaag)\b',
         lambda: (today.date(), today.date())),
        # "tomorrow" / "morgen"
        (r'\b(?:tomorrow|morgen)\b',
         lambda: ((today + timedelta(days=1)).date(), (today + timedelta(days=1)).date())),
    ]

    for pattern, get_range in date_range_patterns:
        match = re.search(pattern, query, re.IGNORECASE)
        if match:
            date_from, date_to = get_range()
            if isinstance(date_from, datetime):
                date_from = date_from.date()
            if isinstance(date_to, datetime):
                date_to = date_to.date()
            result.date_from = date_from
            result.date_to = date_to
            consumed_spans.append((match.start(), match.end()))
            break

    # --- Weekday patterns ---
    if result.date_from is None:
        weekdays = {
            'monday': 0, 'maandag': 0,
            'tuesday': 1, 'dinsdag': 1,
            'wednesday': 2, 'woensdag': 2,
            'thursday': 3, 'donderdag': 3,
            'friday': 4, 'vrijdag': 4,
            'saturday': 5, 'zaterdag': 5,
            'sunday': 6, 'zondag': 6,
        }

        for day_name, day_num in weekdays.items():
            # "last monday" / "afgelopen maandag"
            pattern = r'\b(?:last|vorige|afgelopen)\s+' + day_name + r'\b'
            match = re.search(pattern, query, re.IGNORECASE)
            if match:
                days_back = (today.weekday() - day_num) % 7
                if days_back == 0:
                    days_back = 7
                target = today - timedelta(days=days_back)
                result.date_from = target.date()
                result.date_to = target.date()
                consumed_spans.append((match.start(), match.end()))
                break

            # Just weekday name (upcoming)
            pattern = r'\b' + day_name + r'\b'
            match = re.search(pattern, query, re.IGNORECASE)
            if match:
                days_ahead = (day_num - today.weekday()) % 7
                if days_ahead == 0:
                    days_ahead = 7
                target = today + timedelta(days=days_ahead)
                result.date_from = target.date()
                result.date_to = target.date()
                consumed_spans.append((match.start(), match.end()))
                break

    # --- Time range patterns ---
    time_patterns = [
        # "between 9:00 and 17:00" / "tussen 9:00 en 17:00"
        (r'\b(?:between|tussen)\s+(\d{1,2}):?(\d{2})?\s+(?:and|en)\s+(\d{1,2}):?(\d{2})?\b',
         lambda m: ((int(m.group(1)), int(m.group(2) or 0)), (int(m.group(3)), int(m.group(4) or 0)))),
        # "in the morning" / "ochtend"
        (r'\b(?:in\s+the\s+)?(?:morning|ochtend|s\'?ochtends)\b',
         lambda m: ((6, 0), (12, 0))),
        # "in the afternoon" / "middag"
        (r'\b(?:in\s+the\s+)?(?:afternoon|middag|s\'?middags)\b',
         lambda m: ((12, 0), (18, 0))),
        # "in the evening" / "avond"
        (r'\b(?:in\s+the\s+)?(?:evening|avond|s\'?avonds)\b',
         lambda m: ((18, 0), (23, 0))),
    ]

    for pattern, extractor in time_patterns:
        match = re.search(pattern, query, re.IGNORECASE)
        if match:
            time_range = extractor(match)
            result.time_from = time_range[0]
            result.time_to = time_range[1]
            consumed_spans.append((match.start(), match.end()))
            break

    # --- Extract keywords (everything else) ---
    consumed_spans.sort(reverse=True)
    keywords_text = query
    for start, end in consumed_spans:
        keywords_text = keywords_text[:start] + keywords_text[end:]

    # Clean up and split into keywords
    keywords_text = re.sub(r'\s+', ' ', keywords_text).strip()
    keywords_text = re.sub(r'^[\s,.\-:]+|[\s,.\-:]+$', '', keywords_text)

    if keywords_text:
        # Split on spaces but keep quoted phrases together
        keywords = re.findall(r'"[^"]+"|\'[^\']+\'|\S+', keywords_text)
        result.keywords = [k.strip('"\'') for k in keywords if k.strip('"\'')]

    return result


def _get_month_range(year: int, month: int, ref_year: int) -> Tuple[date, date]:
    """Get the date range for a specific month."""
    import calendar
    first_day = date(year, month, 1)
    last_day = date(year, month, calendar.monthrange(year, month)[1])
    return (first_day, last_day)
