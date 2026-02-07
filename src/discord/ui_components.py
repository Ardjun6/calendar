"""
Discord UI Components - Embeds, Buttons, Modals, Views
Rich interactive components with visual calendar displays.
"""

import discord
from discord import ui
from datetime import datetime, timedelta
from typing import Optional, Callable, Any, List
import calendar
import logging

from config import settings
from src.core import from_utc, format_time_range

logger = logging.getLogger(__name__)


# =============================================================================
# COLOR SCHEME
# =============================================================================

class Colors:
    """Discord embed colors."""
    PRIMARY = 0x5865F2      # Discord blurple
    SUCCESS = 0x57F287      # Green
    WARNING = 0xFEE75C      # Yellow
    ERROR = 0xED4245        # Red
    INFO = 0x5865F2         # Blue
    CALENDAR = 0x3788D8     # Calendar blue
    RECURRING = 0x9B59B6    # Purple for recurring
    ICAL = 0x9E9E9E         # Grey for imported
    MONTH = 0x2ECC71        # Green for month view
    YEAR = 0xE74C3C         # Red for year view


# =============================================================================
# CALENDAR GRID HELPERS
# =============================================================================

# Dutch day names
DAY_NAMES_SHORT = ['Ma', 'Di', 'Wo', 'Do', 'Vr', 'Za', 'Zo']
DAY_NAMES_FULL = ['Maandag', 'Dinsdag', 'Woensdag', 'Donderdag', 'Vrijdag', 'Zaterdag', 'Zondag']

# Dutch month names
MONTH_NAMES = [
    '', 'Januari', 'Februari', 'Maart', 'April', 'Mei', 'Juni',
    'Juli', 'Augustus', 'September', 'Oktober', 'November', 'December'
]

MONTH_NAMES_SHORT = [
    '', 'Jan', 'Feb', 'Mrt', 'Apr', 'Mei', 'Jun',
    'Jul', 'Aug', 'Sep', 'Okt', 'Nov', 'Dec'
]


def get_month_calendar_grid(year: int, month: int, events_by_day: dict) -> str:
    """
    Create a visual month calendar grid with event indicators.

    Args:
        year: Year
        month: Month (1-12)
        events_by_day: Dict mapping day number to event count

    Returns:
        Formatted calendar string
    """
    cal = calendar.Calendar(firstweekday=0)  # Monday first

    lines = []

    # Header with day names
    header = " ".join(f"{d:>3}" for d in DAY_NAMES_SHORT)
    lines.append(f"`{header}`")
    lines.append("`" + "─" * 27 + "`")

    # Calendar weeks
    for week in cal.monthdayscalendar(year, month):
        week_str = []
        for day in week:
            if day == 0:
                week_str.append("   ")
            else:
                event_count = events_by_day.get(day, 0)
                if event_count > 0:
                    # Show dot indicator for events
                    if event_count >= 3:
                        week_str.append(f"*{day:>2}")  # Many events
                    else:
                        week_str.append(f"•{day:>2}")  # Some events
                else:
                    week_str.append(f" {day:>2}")
        lines.append("`" + " ".join(week_str) + "`")

    return "\n".join(lines)


def get_week_calendar_grid(start_date: datetime, events: list, timezone: str) -> str:
    """
    Create a visual week view with time slots.

    Args:
        start_date: First day of the week (Monday)
        events: List of events
        timezone: Timezone for display

    Returns:
        Formatted week view string
    """
    lines = []

    # Header with dates
    header_days = []
    for i in range(7):
        day = start_date + timedelta(days=i)
        header_days.append(f"{DAY_NAMES_SHORT[i]} {day.day:02d}")

    lines.append("`     │" + "│".join(f"{d:^7}" for d in header_days) + "│`")
    lines.append("`─────┼" + "┼".join("───────" for _ in range(7)) + "┤`")

    # Group events by day
    events_by_day = {i: [] for i in range(7)}
    for event in events:
        local_start = from_utc(event.start_time, timezone)
        day_idx = (local_start.date() - start_date.date()).days
        if 0 <= day_idx < 7:
            events_by_day[day_idx].append(event)

    # Time slots (simplified: morning, afternoon, evening)
    time_slots = [
        ("Och.", 6, 12),   # Ochtend (Morning)
        ("Mid.", 12, 18),  # Middag (Afternoon)
        ("Avo.", 18, 24),  # Avond (Evening)
    ]

    for slot_name, start_hour, end_hour in time_slots:
        row = [f"{slot_name:>4} │"]
        for day_idx in range(7):
            day_events = events_by_day[day_idx]
            slot_events = []
            for event in day_events:
                local_start = from_utc(event.start_time, timezone)
                if start_hour <= local_start.hour < end_hour:
                    slot_events.append(event)

            if slot_events:
                count = len(slot_events)
                if count == 1:
                    row.append(f"  {count}●   │")
                else:
                    row.append(f"  {count}●●  │")
            else:
                row.append("   ·   │")

        lines.append("`" + "".join(row) + "`")

    return "\n".join(lines)


def get_year_calendar_grid(year: int, events_by_month: dict) -> str:
    """
    Create a visual year overview with event counts per month.

    Args:
        year: Year
        events_by_month: Dict mapping month (1-12) to event count

    Returns:
        Formatted year overview string
    """
    lines = []

    # 4 rows of 3 months
    for row in range(4):
        month_row = []
        count_row = []

        for col in range(3):
            month = row * 3 + col + 1
            month_name = MONTH_NAMES_SHORT[month]
            count = events_by_month.get(month, 0)

            month_row.append(f"{month_name:^8}")

            if count == 0:
                count_row.append("   ·    ")
            elif count < 5:
                count_row.append(f"  ({count})   ")
            elif count < 10:
                count_row.append(f"  [{count}]  ")
            else:
                count_row.append(f" «{count:>2}»  ")

        lines.append("`" + "│".join(month_row) + "`")
        lines.append("`" + "│".join(count_row) + "`")
        if row < 3:
            lines.append("`" + "─" * 26 + "`")

    return "\n".join(lines)


# =============================================================================
# EVENT EMBEDS
# =============================================================================

def create_event_embed(
    event,
    timezone: str = "Europe/Amsterdam",
    title_prefix: str = "",
    show_id: bool = True,
) -> discord.Embed:
    """Create a rich embed for an event."""
    local_start = from_utc(event.start_time, timezone)
    local_end = from_utc(event.end_time, timezone)

    # Determine color
    if event.rrule:
        color = Colors.RECURRING
    elif getattr(event, 'source', 'internal') == 'ical':
        color = Colors.ICAL
    elif event.color:
        try:
            color = int(event.color.lstrip('#'), 16)
        except (ValueError, AttributeError):
            color = Colors.CALENDAR
    else:
        color = Colors.CALENDAR

    # Build embed
    embed = discord.Embed(
        title=f"{title_prefix}{event.title}",
        color=color
    )

    # Date and time
    if getattr(event, 'all_day', False):
        date_str = local_start.strftime('%A %d %B %Y')
        embed.add_field(name="📅 Wanneer", value=f"{date_str}\nHele dag", inline=False)
    else:
        date_str = local_start.strftime('%A %d %B %Y')
        time_str = f"{local_start.strftime('%H:%M')} – {local_end.strftime('%H:%M')}"
        duration = event.end_time - event.start_time
        duration_min = int(duration.total_seconds() / 60)

        if duration_min >= 60:
            hours = duration_min // 60
            mins = duration_min % 60
            if mins > 0:
                duration_str = f"{hours}u{mins}m"
            else:
                duration_str = f"{hours}u"
        else:
            duration_str = f"{duration_min}m"

        embed.add_field(
            name="📅 Wanneer",
            value=f"{date_str}\n🕐 {time_str} ({duration_str})",
            inline=False
        )

    # Location
    if event.location:
        embed.add_field(name="📍 Locatie", value=event.location, inline=True)

    # Description
    if event.description:
        desc = event.description[:200] + "..." if len(event.description) > 200 else event.description
        embed.add_field(name="📝 Notities", value=desc, inline=False)

    # Recurrence
    if event.rrule:
        from src.core.recurrence import RecurrenceEngine
        engine = RecurrenceEngine()
        components = engine.parse_rrule(event.rrule)
        desc = engine.describe_recurrence(components, language='nl')
        embed.add_field(name="🔁 Herhaling", value=desc, inline=True)

    # Source
    source = getattr(event, 'source', 'internal')
    if source == 'ical':
        embed.add_field(name="📥 Bron", value="iCal import", inline=True)

    # Event ID (for reference)
    if show_id:
        event_id = str(getattr(event, 'id', ''))[:8]
        if event_id:
            embed.set_footer(text=f"ID: {event_id}")

    return embed


def create_event_list_embed(
    events: list,
    title: str = "📅 Events",
    timezone: str = "Europe/Amsterdam",
    show_date: bool = True,
) -> discord.Embed:
    """Create an embed with a list of events."""
    embed = discord.Embed(title=title, color=Colors.CALENDAR)

    if not events:
        embed.description = "*Geen events gevonden*"
        return embed

    lines = []
    for event in events[:15]:  # Limit to 15 events
        local_start = from_utc(event.start_time, timezone)

        if getattr(event, 'all_day', False):
            time_str = "hele dag"
        else:
            time_str = local_start.strftime('%H:%M')

        # Icons
        icons = ""
        if event.rrule:
            icons += "🔁"
        if getattr(event, 'source', '') == 'ical':
            icons += "📥"

        if show_date:
            date_str = local_start.strftime('%d/%m')
            lines.append(f"`{date_str} {time_str}` {icons}{event.title}")
        else:
            lines.append(f"`{time_str}` {icons}{event.title}")

    if len(events) > 15:
        lines.append(f"\n*...en {len(events) - 15} meer*")

    embed.description = "\n".join(lines)
    embed.set_footer(text=f"{len(events)} event(s)")

    return embed


def create_day_embed(
    events: list,
    date: datetime,
    timezone: str = "Europe/Amsterdam",
) -> discord.Embed:
    """Create a detailed day view embed."""
    day_name = DAY_NAMES_FULL[date.weekday()]
    date_str = date.strftime('%d %B %Y')

    embed = discord.Embed(
        title=f"📅 {day_name}",
        description=f"**{date_str}**",
        color=Colors.CALENDAR
    )

    if not events:
        embed.add_field(name="Events", value="*Geen events vandaag*", inline=False)
        return embed

    # Sort by time
    events_sorted = sorted(events, key=lambda e: e.start_time)

    # Group by time period
    morning = []    # 00:00 - 12:00
    afternoon = []  # 12:00 - 18:00
    evening = []    # 18:00 - 24:00
    all_day = []

    for event in events_sorted:
        if getattr(event, 'all_day', False):
            all_day.append(event)
        else:
            local_start = from_utc(event.start_time, timezone)
            hour = local_start.hour
            if hour < 12:
                morning.append(event)
            elif hour < 18:
                afternoon.append(event)
            else:
                evening.append(event)

    def format_event(e):
        local_start = from_utc(e.start_time, timezone)
        local_end = from_utc(e.end_time, timezone)
        icons = "🔁" if e.rrule else ""
        icons += "📥" if getattr(e, 'source', '') == 'ical' else ""
        return f"`{local_start.strftime('%H:%M')}-{local_end.strftime('%H:%M')}` {icons}{e.title}"

    if all_day:
        embed.add_field(
            name="📌 Hele dag",
            value="\n".join(f"• {e.title}" for e in all_day),
            inline=False
        )

    if morning:
        embed.add_field(
            name="🌅 Ochtend",
            value="\n".join(format_event(e) for e in morning),
            inline=False
        )

    if afternoon:
        embed.add_field(
            name="☀️ Middag",
            value="\n".join(format_event(e) for e in afternoon),
            inline=False
        )

    if evening:
        embed.add_field(
            name="🌙 Avond",
            value="\n".join(format_event(e) for e in evening),
            inline=False
        )

    embed.set_footer(text=f"{len(events)} event(s)")

    return embed


def create_week_embed(
    events: list,
    start_date: datetime,
    timezone: str = "Europe/Amsterdam",
    show_grid: bool = True,
) -> discord.Embed:
    """Create a week view embed with optional visual grid."""
    end_date = start_date + timedelta(days=6)

    embed = discord.Embed(
        title="📅 Week Overzicht",
        description=f"**{start_date.strftime('%d %B')} - {end_date.strftime('%d %B %Y')}**",
        color=Colors.CALENDAR
    )

    if not events:
        embed.add_field(name="Events", value="*Geen events deze week*", inline=False)
        return embed

    # Add visual grid if enabled
    if show_grid:
        grid = get_week_calendar_grid(start_date, events, timezone)
        embed.add_field(name="📊 Overzicht", value=grid, inline=False)

    # Group events by day
    days = {}
    for event in events:
        local_start = from_utc(event.start_time, timezone)
        day_key = local_start.strftime('%Y-%m-%d')
        if day_key not in days:
            days[day_key] = []
        days[day_key].append(event)

    # Add each day
    for day_key in sorted(days.keys()):
        day_events = days[day_key]
        day_dt = datetime.strptime(day_key, '%Y-%m-%d')
        day_name = DAY_NAMES_SHORT[day_dt.weekday()]

        lines = []
        for event in sorted(day_events, key=lambda e: e.start_time)[:4]:
            local_start = from_utc(event.start_time, timezone)
            if getattr(event, 'all_day', False):
                time_str = "━━━"
            else:
                time_str = local_start.strftime('%H:%M')
            icons = "🔁" if event.rrule else ""
            lines.append(f"`{time_str}` {icons}{event.title[:25]}")

        if len(day_events) > 4:
            lines.append(f"*+{len(day_events) - 4} meer*")

        embed.add_field(
            name=f"**{day_name} {day_dt.strftime('%d/%m')}**",
            value="\n".join(lines),
            inline=True
        )

    # Add empty fields for alignment (3 columns)
    while len(days) % 3 != 0 and len(days) < 7:
        embed.add_field(name="\u200b", value="\u200b", inline=True)

    embed.set_footer(text=f"{len(events)} event(s) deze week")

    return embed


def create_month_embed(
    events: list,
    year: int,
    month: int,
    timezone: str = "Europe/Amsterdam",
) -> discord.Embed:
    """Create a month view embed with calendar grid."""
    month_name = MONTH_NAMES[month]

    embed = discord.Embed(
        title=f"📅 {month_name} {year}",
        color=Colors.MONTH
    )

    # Count events per day
    events_by_day = {}
    for event in events:
        local_start = from_utc(event.start_time, timezone)
        if local_start.year == year and local_start.month == month:
            day = local_start.day
            events_by_day[day] = events_by_day.get(day, 0) + 1

    # Calendar grid
    grid = get_month_calendar_grid(year, month, events_by_day)
    embed.description = grid

    # Legend
    embed.add_field(
        name="📊 Legenda",
        value="` • ` = 1-2 events\n`* ` = 3+ events",
        inline=True
    )

    # Summary
    total_events = len(events)
    days_with_events = len(events_by_day)
    embed.add_field(
        name="📈 Statistieken",
        value=f"{total_events} events\n{days_with_events} dagen met events",
        inline=True
    )

    # Top 5 busiest days
    if events_by_day:
        busiest = sorted(events_by_day.items(), key=lambda x: -x[1])[:5]
        busy_lines = [f"{day:2d} {month_name[:3]}: {count} events" for day, count in busiest]
        embed.add_field(
            name="🔥 Drukste dagen",
            value="\n".join(busy_lines),
            inline=False
        )

    embed.set_footer(text=f"Gebruik /day <datum> voor details")

    return embed


def create_year_embed(
    events_by_month: dict,
    year: int,
) -> discord.Embed:
    """Create a year overview embed."""
    embed = discord.Embed(
        title=f"📅 Jaar Overzicht {year}",
        color=Colors.YEAR
    )

    # Year grid
    grid = get_year_calendar_grid(year, events_by_month)
    embed.description = grid

    # Total events
    total = sum(events_by_month.values())

    # Busiest month
    if events_by_month:
        busiest_month = max(events_by_month.items(), key=lambda x: x[1])
        busiest_name = MONTH_NAMES[busiest_month[0]]

        embed.add_field(
            name="📈 Totaal",
            value=f"**{total}** events in {year}",
            inline=True
        )

        embed.add_field(
            name="🔥 Drukste maand",
            value=f"{busiest_name}: {busiest_month[1]} events",
            inline=True
        )
    else:
        embed.add_field(
            name="📈 Totaal",
            value="Geen events gevonden",
            inline=False
        )

    # Monthly breakdown
    months_text = []
    for m in range(1, 13):
        count = events_by_month.get(m, 0)
        bar_len = min(count // 2, 10)
        bar = "█" * bar_len if bar_len > 0 else "·"
        months_text.append(f"`{MONTH_NAMES_SHORT[m]:>3}` {bar} {count}")

    # Split into two columns
    embed.add_field(
        name="📊 Per maand",
        value="\n".join(months_text[:6]),
        inline=True
    )
    embed.add_field(
        name="\u200b",
        value="\n".join(months_text[6:]),
        inline=True
    )

    embed.set_footer(text="Gebruik /month <maand> voor details")

    return embed


# =============================================================================
# UTILITY EMBEDS
# =============================================================================

def create_success_embed(message: str, title: str = "✅ Gelukt") -> discord.Embed:
    """Create a success embed."""
    return discord.Embed(title=title, description=message, color=Colors.SUCCESS)


def create_error_embed(message: str, title: str = "❌ Fout") -> discord.Embed:
    """Create an error embed."""
    return discord.Embed(title=title, description=message, color=Colors.ERROR)


def create_info_embed(message: str, title: str = "ℹ️ Info") -> discord.Embed:
    """Create an info embed."""
    return discord.Embed(title=title, description=message, color=Colors.INFO)


def create_warning_embed(message: str, title: str = "⚠️ Waarschuwing") -> discord.Embed:
    """Create a warning embed."""
    return discord.Embed(title=title, description=message, color=Colors.WARNING)


def create_clear_confirm_embed(count: int, period: str) -> discord.Embed:
    """Create a confirmation embed for clearing events."""
    embed = discord.Embed(
        title="🗑️ Events Verwijderen",
        description=f"Weet je zeker dat je **{count}** events wilt verwijderen?",
        color=Colors.WARNING
    )
    embed.add_field(name="Periode", value=period, inline=False)
    embed.add_field(
        name="⚠️ Let op",
        value="Deze actie kan niet ongedaan worden gemaakt!",
        inline=False
    )
    return embed


# =============================================================================
# INTERACTIVE VIEWS
# =============================================================================

class ConfirmView(ui.View):
    """Generic confirmation view with Yes/No buttons."""

    def __init__(self, timeout: float = 60.0):
        super().__init__(timeout=timeout)
        self.value: Optional[bool] = None
        self.interaction: Optional[discord.Interaction] = None

    @ui.button(label="Ja", style=discord.ButtonStyle.success, emoji="✅")
    async def confirm(self, interaction: discord.Interaction, button: ui.Button):
        self.value = True
        self.interaction = interaction
        for child in self.children:
            child.disabled = True
        await interaction.response.edit_message(view=self)
        self.stop()

    @ui.button(label="Nee", style=discord.ButtonStyle.danger, emoji="❌")
    async def cancel(self, interaction: discord.Interaction, button: ui.Button):
        self.value = False
        self.interaction = interaction
        for child in self.children:
            child.disabled = True
        await interaction.response.edit_message(view=self)
        self.stop()

    async def on_timeout(self):
        """Handle view timeout - disable all buttons."""
        for child in self.children:
            child.disabled = True


class DeleteConfirmView(ui.View):
    """Confirmation view for deleting events."""

    def __init__(self, event_id: str, event_title: str, has_series: bool = False, timeout: float = 60.0):
        super().__init__(timeout=timeout)
        self.event_id = event_id
        self.event_title = event_title
        self.has_series = has_series
        self.result: Optional[str] = None  # None, "single", or "series"
        self.interaction: Optional[discord.Interaction] = None
        self.message: Optional[discord.Message] = None

        # If it's a series, add a "delete series" button
        if has_series:
            self.add_item(DeleteSeriesButton())

    async def _disable_and_update(self, interaction: discord.Interaction, status_text: str):
        """Disable buttons and show status."""
        for child in self.children:
            child.disabled = True
        embed = discord.Embed(
            title="🗑️ Event Verwijderen",
            description=status_text,
            color=Colors.INFO
        )
        await interaction.response.edit_message(embed=embed, view=self)

    @ui.button(label="Verwijderen", style=discord.ButtonStyle.danger, emoji="🗑️")
    async def confirm(self, interaction: discord.Interaction, button: ui.Button):
        self.result = "single"
        self.interaction = interaction
        await self._disable_and_update(interaction, "⏳ Bezig met verwijderen...")
        self.stop()

    @ui.button(label="Annuleren", style=discord.ButtonStyle.secondary, emoji="❌")
    async def cancel(self, interaction: discord.Interaction, button: ui.Button):
        self.result = None
        self.interaction = interaction
        for child in self.children:
            child.disabled = True
        embed = discord.Embed(
            title="🗑️ Geannuleerd",
            description="Verwijdering geannuleerd.",
            color=Colors.INFO
        )
        await interaction.response.edit_message(embed=embed, view=self)
        self.stop()

    async def on_timeout(self):
        """Handle view timeout - disable all buttons."""
        for child in self.children:
            child.disabled = True


class DeleteSeriesButton(ui.Button):
    """Button for deleting an entire series."""

    def __init__(self):
        super().__init__(
            label="Verwijder hele serie",
            style=discord.ButtonStyle.danger,
            emoji="📅"
        )

    async def callback(self, interaction: discord.Interaction):
        self.view.result = "series"
        self.view.interaction = interaction
        await self.view._disable_and_update(interaction, "⏳ Bezig met verwijderen van serie...")
        self.view.stop()


class UndoDeleteView(ui.View):
    """View with undo button for recently deleted events."""

    def __init__(self, undo_callback: Callable, timeout: float = 60.0):
        super().__init__(timeout=timeout)
        self.undo_callback = undo_callback
        self.undone: bool = False

    @ui.button(label="↩️ Ongedaan maken", style=discord.ButtonStyle.primary)
    async def undo(self, interaction: discord.Interaction, button: ui.Button):
        self.undone = True
        # Disable button
        button.disabled = True
        button.label = "⏳ Herstellen..."
        await interaction.response.edit_message(view=self)

        # Call the undo callback
        success = await self.undo_callback(interaction)

        if success:
            button.label = "✅ Hersteld"
            button.style = discord.ButtonStyle.success
        else:
            button.label = "❌ Mislukt"
            button.style = discord.ButtonStyle.danger

        await interaction.edit_original_response(view=self)
        self.stop()

    async def on_timeout(self):
        """Handle timeout - disable undo button."""
        for child in self.children:
            child.disabled = True
            child.label = "⏱️ Verlopen"
            child.style = discord.ButtonStyle.secondary


class ClearConfirmView(ui.View):
    """Confirmation view for clearing multiple events."""

    def __init__(self, timeout: float = 30.0):
        super().__init__(timeout=timeout)
        self.value: Optional[bool] = None
        self.interaction: Optional[discord.Interaction] = None

    @ui.button(label="Ja, verwijder alles", style=discord.ButtonStyle.danger, emoji="🗑️")
    async def confirm(self, interaction: discord.Interaction, button: ui.Button):
        self.value = True
        self.interaction = interaction
        for child in self.children:
            child.disabled = True
        await interaction.response.edit_message(view=self)
        self.stop()

    @ui.button(label="Annuleren", style=discord.ButtonStyle.secondary, emoji="❌")
    async def cancel(self, interaction: discord.Interaction, button: ui.Button):
        self.value = False
        self.interaction = interaction
        for child in self.children:
            child.disabled = True
        await interaction.response.edit_message(view=self)
        self.stop()

    async def on_timeout(self):
        """Handle view timeout - disable all buttons."""
        for child in self.children:
            child.disabled = True


class ReminderSnoozeView(ui.View):
    """View for snoozing reminders."""

    def __init__(self, event_id: str, snooze_callback: Optional[Callable] = None, timeout: float = 300.0):
        super().__init__(timeout=timeout)
        self.event_id = event_id
        self.snooze_callback = snooze_callback
        self.snoozed: Optional[int] = None

    async def _do_snooze(self, interaction: discord.Interaction, minutes: int):
        """Handle snooze action."""
        self.snoozed = minutes

        # Disable all buttons
        for child in self.children:
            child.disabled = True

        # Update the message to show snoozed state
        await interaction.response.edit_message(view=self)

        # Call the callback to create new reminder
        if self.snooze_callback:
            channel_id = interaction.channel_id or (interaction.channel.id if interaction.channel else None)
            success = await self.snooze_callback(self.event_id, minutes, interaction.user.id, channel_id)
            if success:
                await interaction.followup.send(
                    f"⏰ Herinnering uitgesteld met {minutes} minuten",
                    ephemeral=True
                )
            else:
                await interaction.followup.send(
                    "❌ Kon herinnering niet uitstellen",
                    ephemeral=True
                )
        else:
            await interaction.followup.send(
                f"⏰ Herinnering uitgesteld met {minutes} minuten",
                ephemeral=True
            )

        self.stop()

    @ui.button(label="5 min", style=discord.ButtonStyle.secondary)
    async def snooze_5(self, interaction: discord.Interaction, button: ui.Button):
        await self._do_snooze(interaction, 5)

    @ui.button(label="15 min", style=discord.ButtonStyle.secondary)
    async def snooze_15(self, interaction: discord.Interaction, button: ui.Button):
        await self._do_snooze(interaction, 15)

    @ui.button(label="1 uur", style=discord.ButtonStyle.secondary)
    async def snooze_60(self, interaction: discord.Interaction, button: ui.Button):
        await self._do_snooze(interaction, 60)

    @ui.button(label="Sluiten", style=discord.ButtonStyle.danger, emoji="✖️")
    async def dismiss(self, interaction: discord.Interaction, button: ui.Button):
        self.snoozed = 0
        # Disable all buttons
        for child in self.children:
            child.disabled = True
        await interaction.response.edit_message(view=self)
        self.stop()

    async def on_timeout(self):
        """Handle view timeout - disable all buttons."""
        for child in self.children:
            child.disabled = True


class CalendarNavigationView(ui.View):
    """Navigation view for calendar displays."""

    def __init__(
        self,
        view_type: str,  # 'day', 'week', 'month', 'year'
        current_date: datetime,
        timezone: str,
        fetch_callback: Callable,
        timeout: float = 300.0
    ):
        super().__init__(timeout=timeout)
        self.view_type = view_type
        self.current_date = current_date
        self.timezone = timezone
        self.fetch_callback = fetch_callback

    def _navigate(self, direction: int, multiplier: int = 1) -> datetime:
        """
        Navigate by the appropriate amount based on view type.
        direction: 1 for forward, -1 for backward
        multiplier: how many units to move (for far navigation)
        """
        from dateutil.relativedelta import relativedelta

        amount = direction * multiplier

        if self.view_type == 'day':
            return self.current_date + timedelta(days=amount)
        elif self.view_type == 'week':
            return self.current_date + timedelta(weeks=amount)
        elif self.view_type == 'month':
            return self.current_date + relativedelta(months=amount)
        else:  # year
            return self.current_date + relativedelta(years=amount)

    @ui.button(label="◀◀", style=discord.ButtonStyle.secondary)
    async def far_previous(self, interaction: discord.Interaction, button: ui.Button):
        self.current_date = self._navigate(-1, 5)
        await self._update(interaction)

    @ui.button(label="◀", style=discord.ButtonStyle.secondary)
    async def previous(self, interaction: discord.Interaction, button: ui.Button):
        self.current_date = self._navigate(-1, 1)
        await self._update(interaction)

    @ui.button(label="Vandaag", style=discord.ButtonStyle.primary)
    async def today(self, interaction: discord.Interaction, button: ui.Button):
        from src.core import now_in_timezone
        self.current_date = now_in_timezone(self.timezone)
        await self._update(interaction)

    @ui.button(label="▶", style=discord.ButtonStyle.secondary)
    async def next(self, interaction: discord.Interaction, button: ui.Button):
        self.current_date = self._navigate(1, 1)
        await self._update(interaction)

    @ui.button(label="▶▶", style=discord.ButtonStyle.secondary)
    async def far_next(self, interaction: discord.Interaction, button: ui.Button):
        self.current_date = self._navigate(1, 5)
        await self._update(interaction)

    async def _update(self, interaction: discord.Interaction):
        embed = await self.fetch_callback(self.current_date, self.view_type)
        await interaction.response.edit_message(embed=embed, view=self)

    async def on_timeout(self):
        """Handle view timeout - disable all buttons."""
        for child in self.children:
            child.disabled = True


# =============================================================================
# MODALS
# =============================================================================

class AddEventModal(ui.Modal, title="📅 Nieuw Event"):
    """Modal for adding a new event."""

    titel = ui.TextInput(
        label="Titel",
        placeholder="Bijv: Team Meeting",
        max_length=200,
        required=True
    )

    datum = ui.TextInput(
        label="Datum",
        placeholder="Bijv: morgen, maandag, 15-02-2026",
        max_length=50,
        required=True
    )

    tijd = ui.TextInput(
        label="Tijd",
        placeholder="Bijv: 14:00",
        max_length=10,
        required=True
    )

    duur = ui.TextInput(
        label="Duur",
        placeholder="Bijv: 1h, 30m, 1h30m (standaard: 1h)",
        max_length=20,
        required=False,
        default="1h"
    )

    notities = ui.TextInput(
        label="Notities",
        placeholder="Optionele beschrijving...",
        style=discord.TextStyle.paragraph,
        max_length=500,
        required=False
    )

    def __init__(self, callback: Callable):
        super().__init__()
        self.callback = callback

    async def on_submit(self, interaction: discord.Interaction):
        try:
            await self.callback(
                interaction,
                self.titel.value,
                self.datum.value,
                self.tijd.value,
                self.duur.value or "1h",
                self.notities.value
            )
        except Exception as e:
            logger.exception(f"Error in modal submission: {e}")
            # Check if we already responded
            if not interaction.response.is_done():
                await interaction.response.send_message(
                    embed=discord.Embed(
                        title="❌ Fout",
                        description=f"Kon event niet toevoegen: {str(e)}",
                        color=Colors.ERROR
                    ),
                    ephemeral=True
                )
            else:
                await interaction.followup.send(
                    embed=discord.Embed(
                        title="❌ Fout",
                        description=f"Kon event niet toevoegen: {str(e)}",
                        color=Colors.ERROR
                    ),
                    ephemeral=True
                )

    async def on_error(self, interaction: discord.Interaction, error: Exception):
        """Handle errors in modal submission."""
        logger.exception(f"Modal error: {error}")
        try:
            if not interaction.response.is_done():
                await interaction.response.send_message(
                    embed=discord.Embed(
                        title="❌ Fout",
                        description="Er is iets misgegaan bij het toevoegen van het event. Probeer het opnieuw.",
                        color=Colors.ERROR
                    ),
                    ephemeral=True
                )
            else:
                await interaction.followup.send(
                    embed=discord.Embed(
                        title="❌ Fout",
                        description="Er is iets misgegaan bij het toevoegen van het event. Probeer het opnieuw.",
                        color=Colors.ERROR
                    ),
                    ephemeral=True
                )
        except Exception:
            pass  # Interaction may have expired

