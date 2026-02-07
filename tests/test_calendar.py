"""
Tests for the Calendar Application.
"""

import pytest
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

# Test configuration
pytest_plugins = ['pytest_asyncio']


class TestRecurrenceEngine:
    """Tests for the recurrence engine."""

    def setup_method(self):
        from src.core.recurrence import RecurrenceEngine
        self.engine = RecurrenceEngine()

    def test_parse_weekly(self):
        result = self.engine.parse_recurrence('weekly')
        assert result['freq'] == 'WEEKLY'
        assert result['interval'] == 1

    def test_parse_2w(self):
        result = self.engine.parse_recurrence('2w')
        assert result['freq'] == 'WEEKLY'
        assert result['interval'] == 2

    def test_parse_weekly_with_days(self):
        result = self.engine.parse_recurrence('weekly@mon,wed,fri')
        assert result['freq'] == 'WEEKLY'
        assert result['byday'] == ['MO', 'WE', 'FR']

    def test_parse_with_until(self):
        result = self.engine.parse_recurrence('weekly', until_str='2026-12-31')
        assert result['until'] == '20261231T235959Z'

    def test_parse_with_count(self):
        result = self.engine.parse_recurrence('monthly', count=10)
        assert result['count'] == 10

    def test_parse_dutch_daily(self):
        result = self.engine.parse_recurrence('dagelijks')
        assert result['freq'] == 'DAILY'

    def test_parse_dutch_days(self):
        result = self.engine.parse_recurrence('weekly@ma,wo,vr')
        assert result['byday'] == ['MO', 'WE', 'FR']

    def test_build_rrule(self):
        recurrence = {
            'freq': 'WEEKLY',
            'interval': 2,
            'byday': ['MO', 'WE', 'FR'],
        }
        rrule = self.engine.build_rrule(recurrence)
        assert 'FREQ=WEEKLY' in rrule
        assert 'INTERVAL=2' in rrule
        assert 'BYDAY=MO,WE,FR' in rrule

    def test_build_rrule_with_count(self):
        recurrence = {
            'freq': 'MONTHLY',
            'interval': 1,
            'count': 12,
        }
        rrule = self.engine.build_rrule(recurrence)
        assert 'FREQ=MONTHLY' in rrule
        assert 'COUNT=12' in rrule

    def test_describe_recurrence_nl(self):
        recurrence = {
            'freq': 'WEEKLY',
            'interval': 2,
            'byday': ['MO', 'WE', 'FR'],
        }
        desc = self.engine.describe_recurrence(recurrence, 'nl')
        assert 'elke 2 weken' in desc
        assert 'ma' in desc

    def test_describe_recurrence_en(self):
        recurrence = {
            'freq': 'DAILY',
            'interval': 1,
        }
        desc = self.engine.describe_recurrence(recurrence, 'en')
        assert 'daily' in desc


class TestTimezoneUtils:
    """Tests for timezone utilities."""

    def test_to_utc(self):
        from src.core.timezone_utils import to_utc

        # Amsterdam is UTC+1 in winter
        local_dt = datetime(2026, 1, 15, 10, 0, 0)
        utc_dt = to_utc(local_dt, 'Europe/Amsterdam')

        assert utc_dt.hour == 9  # UTC is 1 hour behind

    def test_from_utc(self):
        from src.core.timezone_utils import from_utc
        import pytz

        utc_dt = pytz.UTC.localize(datetime(2026, 1, 15, 9, 0, 0))
        local_dt = from_utc(utc_dt, 'Europe/Amsterdam')

        assert local_dt.hour == 10

    def test_parse_datetime_today(self):
        from src.core.timezone_utils import parse_datetime

        result = parse_datetime('today', '10:00', 'UTC')
        assert result is not None
        assert result.hour == 10

    def test_parse_datetime_tomorrow(self):
        from src.core.timezone_utils import parse_datetime, now_in_timezone

        result = parse_datetime('tomorrow', '14:30', 'UTC')
        now = now_in_timezone('UTC')

        assert result is not None
        assert result.date() == (now + timedelta(days=1)).date()
        assert result.hour == 14
        assert result.minute == 30

    def test_parse_datetime_weekday(self):
        from src.core.timezone_utils import parse_datetime

        result = parse_datetime('monday', '09:00', 'UTC')
        assert result is not None
        assert result.weekday() == 0  # Monday

    def test_parse_datetime_dutch_weekday(self):
        from src.core.timezone_utils import parse_datetime

        result = parse_datetime('vrijdag', '15:00', 'UTC')
        assert result is not None
        assert result.weekday() == 4  # Friday

    def test_parse_datetime_date_formats(self):
        from src.core.timezone_utils import parse_datetime

        # YYYY-MM-DD
        result = parse_datetime('2026-03-15', '10:00', 'UTC')
        assert result.year == 2026
        assert result.month == 3
        assert result.day == 15

        # DD-MM-YYYY
        result = parse_datetime('15-03-2026', '10:00', 'UTC')
        assert result.year == 2026
        assert result.month == 3
        assert result.day == 15

    def test_parse_duration(self):
        from src.core.timezone_utils import parse_duration

        assert parse_duration('60m') == 60
        assert parse_duration('1h') == 60
        assert parse_duration('1h30m') == 90
        assert parse_duration('1.5h') == 90
        assert parse_duration('2u') == 120
        assert parse_duration('1u30m') == 90
        assert parse_duration('90') == 90  # Assumed minutes

    def test_get_day_bounds(self):
        from src.core.timezone_utils import get_day_bounds
        import pytz

        dt = datetime(2026, 3, 15, 12, 0, 0)
        start, end = get_day_bounds(dt, 'Europe/Amsterdam')

        # Should span 24 hours
        assert (end - start).total_seconds() == 86400

    def test_get_week_bounds(self):
        from src.core.timezone_utils import get_week_bounds

        # Wednesday
        dt = datetime(2026, 3, 18, 12, 0, 0)
        start, end = get_week_bounds(dt, 'UTC')

        # Should span 7 days
        assert (end - start).days == 7


class TestICalParser:
    """Tests for iCal parsing."""

    def test_parse_simple_event(self):
        from src.ical.fetcher import ICalFetcher

        ical_content = """BEGIN:VCALENDAR
VERSION:2.0
BEGIN:VEVENT
DTSTART:20260215T100000Z
DTEND:20260215T110000Z
SUMMARY:Test Event
DESCRIPTION:Test description
UID:test-123
END:VEVENT
END:VCALENDAR"""

        fetcher = ICalFetcher()
        events = fetcher.parse_feed(ical_content, 'Test', lookahead_days=365)

        assert len(events) == 1
        assert events[0]['title'] == '[Test] Test Event'
        assert events[0]['ical_uid'] == 'test-123'

    def test_parse_all_day_event(self):
        from src.ical.fetcher import ICalFetcher

        ical_content = """BEGIN:VCALENDAR
VERSION:2.0
BEGIN:VEVENT
DTSTART;VALUE=DATE:20260215
DTEND;VALUE=DATE:20260216
SUMMARY:All Day Event
UID:allday-123
END:VEVENT
END:VCALENDAR"""

        fetcher = ICalFetcher()
        events = fetcher.parse_feed(ical_content, 'Test', lookahead_days=365)

        assert len(events) == 1
        assert events[0]['all_day'] == True

    def test_parse_recurring_event(self):
        from src.ical.fetcher import ICalFetcher

        ical_content = """BEGIN:VCALENDAR
VERSION:2.0
BEGIN:VEVENT
DTSTART:20260215T100000Z
DTEND:20260215T110000Z
SUMMARY:Weekly Meeting
RRULE:FREQ=WEEKLY;BYDAY=MO
UID:recurring-123
END:VEVENT
END:VCALENDAR"""

        fetcher = ICalFetcher()
        events = fetcher.parse_feed(ical_content, 'Test', lookahead_days=365)

        assert len(events) == 1
        assert events[0]['rrule'] is not None
        assert 'FREQ=WEEKLY' in events[0]['rrule']

    def test_parse_event_with_location(self):
        from src.ical.fetcher import ICalFetcher

        ical_content = """BEGIN:VCALENDAR
VERSION:2.0
BEGIN:VEVENT
DTSTART:20260215T100000Z
DTEND:20260215T110000Z
SUMMARY:Office Meeting
LOCATION:Conference Room A
UID:location-123
END:VEVENT
END:VCALENDAR"""

        fetcher = ICalFetcher()
        events = fetcher.parse_feed(ical_content, 'Test', lookahead_days=365)

        assert len(events) == 1
        assert events[0]['location'] == 'Conference Room A'


class TestCommandParsing:
    """Tests for Discord command parsing."""

    def setup_method(self):
        from src.discord.bot import CalendarBot
        self.bot = CalendarBot()

    def test_parse_add_simple(self):
        result = self.bot.parse_add_command('!add tomorrow 10:00 Meeting 1h')

        assert result is not None
        assert result['date'] == 'tomorrow'
        assert result['time'] == '10:00'
        assert result['title'] == 'Meeting'
        assert result['duration'] == 60

    def test_parse_add_with_notes(self):
        result = self.bot.parse_add_command('!add tomorrow 10:00 Meeting 1h | Important notes')

        assert result is not None
        assert result['notes'] == 'Important notes'

    def test_parse_add_with_repeat(self):
        result = self.bot.parse_add_command('!add monday 09:00 Standup 30m repeat=weekly')

        assert result is not None
        assert result['rrule'] is not None
        assert 'FREQ=WEEKLY' in result['rrule']

    def test_parse_add_with_repeat_days(self):
        result = self.bot.parse_add_command('!add monday 09:00 Standup 30m repeat=weekly@mon,wed,fri')

        assert result is not None
        assert 'BYDAY=MO,WE,FR' in result['rrule']

    def test_parse_add_with_count(self):
        result = self.bot.parse_add_command('!add tomorrow 10:00 Therapy 1h repeat=2w count=10')

        assert result is not None
        assert 'COUNT=10' in result['rrule']

    def test_parse_add_with_tags(self):
        result = self.bot.parse_add_command('!add tomorrow 10:00 Meeting 1h #work #important')

        assert result is not None
        assert 'work' in result['tags']
        assert 'important' in result['tags']

    def test_parse_edit_title(self):
        result = self.bot.parse_edit_command('!edit abc123 title=New Title')

        assert result is not None
        assert result['event_id'] == 'abc123'
        assert result['title'] == 'New Title'

    def test_parse_edit_reschedule(self):
        result = self.bot.parse_edit_command('!edit abc123 2026-03-15 14:00')

        assert result is not None
        assert result['date'] == '2026-03-15'
        assert result['time'] == '14:00'

    def test_parse_edit_remove_recurrence(self):
        result = self.bot.parse_edit_command('!edit abc123 repeat=none')

        assert result is not None
        assert result['remove_recurrence'] == True


class TestEventFormatting:
    """Tests for event display formatting."""

    def test_format_time_range(self):
        from src.core.timezone_utils import format_time_range
        import pytz

        start = pytz.UTC.localize(datetime(2026, 3, 15, 10, 0, 0))
        end = pytz.UTC.localize(datetime(2026, 3, 15, 11, 30, 0))

        result = format_time_range(start, end, 'UTC')
        assert '10:00' in result
        assert '11:30' in result

    def test_format_all_day(self):
        from src.core.timezone_utils import format_time_range
        import pytz

        start = pytz.UTC.localize(datetime(2026, 3, 15, 0, 0, 0))
        end = pytz.UTC.localize(datetime(2026, 3, 16, 0, 0, 0))

        result = format_time_range(start, end, 'UTC', all_day=True)
        assert 'Hele dag' in result


# Integration tests would go here with actual database
class TestDatabaseIntegration:
    """Integration tests for database operations."""

    @pytest.mark.asyncio
    async def test_create_calendar(self):
        """Test creating a calendar."""
        # This would require a test database
        pass

    @pytest.mark.asyncio
    async def test_create_event(self):
        """Test creating an event."""
        # This would require a test database
        pass

    @pytest.mark.asyncio
    async def test_query_events(self):
        """Test querying events."""
        # This would require a test database
        pass


if __name__ == '__main__':
    pytest.main([__file__, '-v'])
