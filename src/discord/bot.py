"""
Discord Calendar Bot - Improved Version
Features: Slash commands, Embeds, Buttons, Modals

Note: All datetimes from the database are naive UTC.
Use from_utc() to convert for display, parse_datetime() for user input.
"""

import logging
from datetime import datetime, timedelta
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands, tasks

from config import settings
from src.database import get_session
from src.core import (
    CalendarService,
    RecurrenceEngine,
    parse_datetime,
    parse_duration,
    from_utc,
    get_timezone,
    now_in_timezone,
    now_utc_naive,
    parse_natural_event,
    parsed_event_to_datetime,
    parse_smart_search,
    SharingService,
    CategoryService,
    PreferencesService,
)
from src.ical import ICalSourceService, ICalSyncService
from .ui_components import (
    create_event_embed,
    create_event_list_embed,
    create_week_embed,
    create_month_embed,
    create_year_embed,
    create_day_embed,
    create_success_embed,
    create_error_embed,
    create_info_embed,
    ConfirmView,
    DeleteConfirmView,
    UndoDeleteView,
    ReminderSnoozeView,
    AddEventModal,
    Colors,
)

logger = logging.getLogger(__name__)


class CalendarBot(commands.Bot):
    """Discord bot for calendar management with slash commands."""

    def __init__(self):
        intents = discord.Intents.default()
        intents.message_content = True

        super().__init__(
            command_prefix='!',
            intents=intents,
            help_command=None
        )

        self.recurrence_engine = RecurrenceEngine()
        self.timezone = settings.default_timezone
        self.language = settings.bot_language

        # Undo cache: {user_id: {'event_data': {...}, 'deleted_at': datetime, 'message': Message}}
        self._undo_cache: dict[str, dict] = {}

    async def setup_hook(self):
        """Called when the bot is starting up."""
        # Register slash commands
        await self._register_commands()

        # Sync commands globally and to specific guilds for instant updates
        try:
            # Global sync (can take up to 1 hour to propagate)
            synced = await self.tree.sync()
            logger.info(f"Synced {len(synced)} slash commands globally")

            # Also sync to specific guilds for instant updates
            # Get all guilds the bot is in
            for guild in self.guilds:
                try:
                    self.tree.copy_global_to(guild=guild)
                    await self.tree.sync(guild=guild)
                    logger.info(f"Synced commands to guild: {guild.name}")
                except Exception as e:
                    logger.warning(f"Failed to sync to guild {guild.name}: {e}")

        except Exception as e:
            logger.error(f"Failed to sync commands: {e}")

        # Start background tasks
        if settings.reminders_enabled:
            self.reminder_task.start()

        if settings.ical_sync_interval > 0:
            self.ical_sync_task.start()

    async def _register_commands(self):
        """Register all slash commands."""

        # =================================================================
        # /add - Add Event
        # =================================================================
        @self.tree.command(name="add", description="📅 Voeg een nieuw event toe")
        @app_commands.describe(
            datum="Datum (morgen, maandag, 15-02-2026)",
            tijd="Tijd (09:00)",
            titel="Event titel",
            duur="Duur (1h, 30m, 1h30m)",
            herhaal="Herhaling (weekly, daily, weekly@ma,wo,vr)",
            notities="Optionele notities"
        )
        async def add_command(
            interaction: discord.Interaction,
            datum: str,
            tijd: str,
            titel: str,
            duur: str = "1h",
            herhaal: Optional[str] = None,
            notities: Optional[str] = None
        ):
            await self._handle_add(interaction, datum, tijd, titel, duur, herhaal, notities)

        # =================================================================
        # /quick - Quick Add with Modal
        # =================================================================
        @self.tree.command(name="quick", description="📝 Snel event toevoegen met formulier")
        async def quick_command(interaction: discord.Interaction):
            modal = AddEventModal(self._handle_modal_add)
            await interaction.response.send_modal(modal)

        # =================================================================
        # /nieuw - Natural Language Add
        # =================================================================
        @self.tree.command(name="nieuw", description="📝 Event toevoegen met natuurlijke taal")
        @app_commands.describe(
            tekst="Beschrijf je event (bijv: 'meeting morgen 14:00 2u' of 'tandarts vrijdag 10:30')"
        )
        async def nieuw_command(interaction: discord.Interaction, tekst: str):
            await self._handle_natural_add(interaction, tekst)

        # English alias
        @self.tree.command(name="new", description="📝 Add event with natural language")
        @app_commands.describe(
            text="Describe your event (e.g., 'meeting tomorrow at 2pm for 2 hours')"
        )
        async def new_command(interaction: discord.Interaction, text: str):
            await self._handle_natural_add(interaction, text)

        # =================================================================
        # /today - Today's Events
        # =================================================================
        @self.tree.command(name="today", description="📅 Bekijk events van vandaag")
        async def today_command(interaction: discord.Interaction):
            await self._handle_day(interaction, now_in_timezone(self.timezone), "Vandaag")

        # Aliases
        @self.tree.command(name="vandaag", description="📅 Bekijk events van vandaag")
        async def vandaag_command(interaction: discord.Interaction):
            await self._handle_day(interaction, now_in_timezone(self.timezone), "Vandaag")

        # =================================================================
        # /tomorrow - Tomorrow's Events
        # =================================================================
        @self.tree.command(name="tomorrow", description="📅 Bekijk events van morgen")
        async def tomorrow_command(interaction: discord.Interaction):
            tomorrow = now_in_timezone(self.timezone) + timedelta(days=1)
            await self._handle_day(interaction, tomorrow, "Morgen")

        @self.tree.command(name="morgen", description="📅 Bekijk events van morgen")
        async def morgen_command(interaction: discord.Interaction):
            tomorrow = now_in_timezone(self.timezone) + timedelta(days=1)
            await self._handle_day(interaction, tomorrow, "Morgen")

        # =================================================================
        # /week - This Week's Events
        # =================================================================
        @self.tree.command(name="week", description="📅 Bekijk events van deze week")
        async def week_command(interaction: discord.Interaction):
            await self._handle_week(interaction)

        # =================================================================
        # /month - Month View
        # =================================================================
        @self.tree.command(name="month", description="📅 Bekijk maandoverzicht")
        @app_commands.describe(maand="Maand (januari, 1, 01, jan) - standaard: huidige maand")
        async def month_command(interaction: discord.Interaction, maand: Optional[str] = None):
            await self._handle_month(interaction, maand)

        @self.tree.command(name="maand", description="📅 Bekijk maandoverzicht")
        @app_commands.describe(maand="Maand (januari, 1, 01, jan) - standaard: huidige maand")
        async def maand_command(interaction: discord.Interaction, maand: Optional[str] = None):
            await self._handle_month(interaction, maand)

        # =================================================================
        # /year - Year View
        # =================================================================
        @self.tree.command(name="year", description="📅 Bekijk jaaroverzicht")
        @app_commands.describe(jaar="Jaar (2026) - standaard: huidig jaar")
        async def year_command(interaction: discord.Interaction, jaar: Optional[int] = None):
            await self._handle_year(interaction, jaar)

        @self.tree.command(name="jaar", description="📅 Bekijk jaaroverzicht")
        @app_commands.describe(jaar="Jaar (2026) - standaard: huidig jaar")
        async def jaar_command(interaction: discord.Interaction, jaar: Optional[int] = None):
            await self._handle_year(interaction, jaar)

        # =================================================================
        # /day - Specific Day View
        # =================================================================
        @self.tree.command(name="day", description="📅 Bekijk dag in detail")
        @app_commands.describe(datum="Datum (morgen, maandag, 15-02-2026)")
        async def day_command(interaction: discord.Interaction, datum: Optional[str] = None):
            if datum:
                date_dt = parse_datetime(datum, timezone=self.timezone)
                if not date_dt:
                    await interaction.response.send_message(
                        embed=create_error_embed(f"Kon datum '{datum}' niet herkennen."),
                        ephemeral=True
                    )
                    return
            else:
                date_dt = now_in_timezone(self.timezone)
            await self._handle_day_detail(interaction, date_dt)

        # =================================================================
        # /clear - Clear Chat Messages
        # =================================================================
        @self.tree.command(name="clear", description="🧹 Verwijder berichten in dit kanaal")
        @app_commands.describe(
            aantal="Aantal berichten om te verwijderen (1-100, standaard: 100)"
        )
        async def clear_command(
            interaction: discord.Interaction,
            aantal: Optional[int] = 100
        ):
            await self._handle_clear_messages(interaction, aantal)

        # =================================================================
        # /on - Events on Specific Date
        # =================================================================
        @self.tree.command(name="on", description="📅 Bekijk events op een specifieke datum")
        @app_commands.describe(datum="Datum (15-02-2026, maandag, volgende week)")
        async def on_command(interaction: discord.Interaction, datum: str):
            date_dt = parse_datetime(datum, timezone=self.timezone)
            if not date_dt:
                await interaction.response.send_message(
                    embed=create_error_embed(f"Kon datum '{datum}' niet herkennen."),
                    ephemeral=True
                )
                return

            label = date_dt.strftime('%A %d %B %Y')
            await self._handle_day(interaction, date_dt, label)

        # =================================================================
        # /edit - Edit Event
        # =================================================================
        @self.tree.command(name="edit", description="✏️ Bewerk een event")
        @app_commands.describe(
            event_id="Event ID (eerste 8 karakters)",
            titel="Nieuwe titel",
            datum="Nieuwe datum",
            tijd="Nieuwe tijd",
            duur="Nieuwe duur",
            notities="Nieuwe notities"
        )
        async def edit_command(
            interaction: discord.Interaction,
            event_id: str,
            titel: Optional[str] = None,
            datum: Optional[str] = None,
            tijd: Optional[str] = None,
            duur: Optional[str] = None,
            notities: Optional[str] = None
        ):
            await self._handle_edit(interaction, event_id, titel, datum, tijd, duur, notities)

        # =================================================================
        # /del - Delete Event
        # =================================================================
        @self.tree.command(name="del", description="🗑️ Verwijder een event")
        @app_commands.describe(event_id="Event ID (eerste 8 karakters)")
        async def del_command(interaction: discord.Interaction, event_id: str):
            await self._handle_delete(interaction, event_id)

        # =================================================================
        # /search - Search Events
        # =================================================================
        @self.tree.command(name="search", description="🔍 Zoek events")
        @app_commands.describe(query="Zoekterm")
        async def search_command(interaction: discord.Interaction, query: str):
            await self._handle_search(interaction, query)

        # =================================================================
        # /ical - iCal Management
        # =================================================================
        ical_group = app_commands.Group(name="ical", description="📥 iCal kalender integratie")

        @ical_group.command(name="add", description="Voeg een iCal bron toe")
        @app_commands.describe(url="iCal URL", naam="Naam voor deze kalender")
        async def ical_add(interaction: discord.Interaction, url: str, naam: str = "iCal Import"):
            await self._handle_ical_add(interaction, url, naam)

        @ical_group.command(name="list", description="Toon alle iCal bronnen")
        async def ical_list(interaction: discord.Interaction):
            await self._handle_ical_list(interaction)

        @ical_group.command(name="remove", description="Verwijder een iCal bron")
        @app_commands.describe(source_id="Bron ID")
        async def ical_remove(interaction: discord.Interaction, source_id: str):
            await self._handle_ical_remove(interaction, source_id)

        @ical_group.command(name="sync", description="Synchroniseer iCal bronnen")
        @app_commands.describe(source_id="Specifieke bron ID (optioneel)")
        async def ical_sync(interaction: discord.Interaction, source_id: Optional[str] = None):
            await self._handle_ical_sync(interaction, source_id)

        self.tree.add_command(ical_group)

        # =================================================================
        # /share - Calendar Sharing
        # =================================================================
        share_group = app_commands.Group(name="share", description="Deel je kalender")

        @share_group.command(name="add", description="Deel kalender met iemand")
        @app_commands.describe(
            user="Gebruiker om mee te delen",
            permission="Toegangsniveau"
        )
        @app_commands.choices(permission=[
            app_commands.Choice(name="Alleen bekijken", value="view"),
            app_commands.Choice(name="Bewerken", value="edit"),
        ])
        async def share_add(
            interaction: discord.Interaction,
            user: discord.User,
            permission: str = "view"
        ):
            await self._handle_share_add(interaction, user, permission)

        @share_group.command(name="remove", description="Verwijder iemands toegang")
        @app_commands.describe(user="Gebruiker om te verwijderen")
        async def share_remove(interaction: discord.Interaction, user: discord.User):
            await self._handle_share_remove(interaction, user)

        @share_group.command(name="list", description="Toon met wie je deelt")
        async def share_list(interaction: discord.Interaction):
            await self._handle_share_list(interaction)

        @share_group.command(name="shared", description="Toon kalenders die met jou gedeeld zijn")
        async def share_shared(interaction: discord.Interaction):
            await self._handle_shared_with_me(interaction)

        self.tree.add_command(share_group)

        # =================================================================
        # /category - Event Categories
        # =================================================================
        cat_group = app_commands.Group(name="category", description="Event categorieën")

        @cat_group.command(name="list", description="Toon je categorieën")
        async def cat_list(interaction: discord.Interaction):
            await self._handle_category_list(interaction)

        @cat_group.command(name="add", description="Maak nieuwe categorie")
        @app_commands.describe(
            naam="Naam van de categorie",
            kleur="Kleur (hex, bijv: #ff5733)",
            emoji="Emoji voor de categorie"
        )
        async def cat_add(
            interaction: discord.Interaction,
            naam: str,
            kleur: str = "#3788d8",
            emoji: str = "📅"
        ):
            await self._handle_category_add(interaction, naam, kleur, emoji)

        @cat_group.command(name="remove", description="Verwijder een categorie")
        @app_commands.describe(naam="Naam van de categorie")
        async def cat_remove(interaction: discord.Interaction, naam: str):
            await self._handle_category_remove(interaction, naam)

        self.tree.add_command(cat_group)

        # =================================================================
        # /conflicts - Conflict Detection
        # =================================================================
        @self.tree.command(name="conflicts", description="🔍 Check voor dubbele afspraken")
        @app_commands.describe(datum="Datum om te checken (standaard: vandaag)")
        async def conflicts_command(interaction: discord.Interaction, datum: Optional[str] = None):
            await self._handle_conflicts(interaction, datum)

        # =================================================================
        # /free - Find Free Slots
        # =================================================================
        @self.tree.command(name="free", description="🕐 Vind vrije tijdslots")
        @app_commands.describe(
            datum="Datum (standaard: vandaag)",
            duur="Minimale duur nodig (standaard: 1u)"
        )
        async def free_command(
            interaction: discord.Interaction,
            datum: Optional[str] = None,
            duur: str = "1u"
        ):
            await self._handle_free_slots(interaction, datum, duur)

        # =================================================================
        # /prefs - User Preferences
        # =================================================================
        prefs_group = app_commands.Group(name="prefs", description="Instellingen")

        @prefs_group.command(name="show", description="Toon je instellingen")
        async def prefs_show(interaction: discord.Interaction):
            await self._handle_prefs_show(interaction)

        @prefs_group.command(name="digest", description="Dagelijkse samenvatting aan/uit")
        @app_commands.describe(
            enabled="Aan of uit",
            tijd="Tijd voor digest (HH:MM)"
        )
        async def prefs_digest(
            interaction: discord.Interaction,
            enabled: bool,
            tijd: str = "08:00"
        ):
            await self._handle_prefs_digest(interaction, enabled, tijd)

        @prefs_group.command(name="timezone", description="Stel je tijdzone in")
        @app_commands.describe(timezone="Tijdzone (bijv: Europe/Amsterdam)")
        async def prefs_timezone(interaction: discord.Interaction, timezone: str):
            await self._handle_prefs_timezone(interaction, timezone)

        self.tree.add_command(prefs_group)

        # =================================================================
        # /help - Help
        # =================================================================
        @self.tree.command(name="help", description="❓ Toon help informatie")
        async def help_command(interaction: discord.Interaction):
            await self._handle_help(interaction)

    # =========================================================================
    # COMMAND HANDLERS
    # =========================================================================

    async def _handle_add(
        self,
        interaction: discord.Interaction,
        datum: str,
        tijd: str,
        titel: str,
        duur: str,
        herhaal: Optional[str],
        notities: Optional[str]
    ):
        """Handle /add command."""
        await interaction.response.defer()

        try:
            # Parse inputs
            start_time = parse_datetime(datum, tijd, self.timezone)
            if not start_time:
                await interaction.followup.send(
                    embed=create_error_embed("Kon datum/tijd niet herkennen."),
                    ephemeral=True
                )
                return

            duration = parse_duration(duur) or 60
            end_time = start_time + timedelta(minutes=duration)

            # Parse recurrence
            rrule = None
            if herhaal:
                recurrence = self.recurrence_engine.parse_recurrence(herhaal)
                if recurrence:
                    rrule = self.recurrence_engine.build_rrule(recurrence)

            # Create event
            async with get_session() as session:
                service = CalendarService(session)
                event = await service.create_event(
                    owner_id=str(interaction.user.id),
                    title=titel,
                    start_time=start_time,
                    end_time=end_time,
                    timezone=self.timezone,
                    description=notities,
                    rrule=rrule,
                )
                await session.commit()

            # Send response
            embed = create_event_embed(event, self.timezone, "✅ Toegevoegd: ")
            await interaction.followup.send(embed=embed)

        except Exception as e:
            logger.exception(f"Error adding event: {e}")
            await interaction.followup.send(
                embed=create_error_embed(f"Kon event niet toevoegen: {str(e)}"),
                ephemeral=True
            )

    async def _handle_modal_add(
        self,
        interaction: discord.Interaction,
        title: str,
        date: str,
        time: str,
        duration: str,
        notes: Optional[str]
    ):
        """Handle modal submission for adding events."""
        await self._handle_add(interaction, date, time, title, duration, None, notes)

    async def _handle_natural_add(self, interaction: discord.Interaction, text: str):
        """Handle /nieuw and /new commands with natural language parsing."""
        await interaction.response.defer()

        try:
            # Parse the natural language input
            parsed = parse_natural_event(text, self.timezone)

            # Check if we have enough info
            if not parsed.is_complete():
                missing = parsed.get_missing()

                # Build helpful error message
                embed = discord.Embed(
                    title="❓ Meer informatie nodig",
                    description=f"Ik kon niet alles uit je tekst halen.\n\n**Ontbrekend:** {', '.join(missing)}",
                    color=Colors.WARNING
                )

                # Show what we did understand
                understood = []
                if parsed.title:
                    understood.append(f"📝 Titel: **{parsed.title}**")
                if parsed.date:
                    understood.append(f"📅 Datum: **{parsed.date.strftime('%d-%m-%Y')}**")
                if parsed.time:
                    understood.append(f"🕐 Tijd: **{parsed.time[0]:02d}:{parsed.time[1]:02d}**")
                if parsed.duration_minutes:
                    if parsed.duration_minutes == -1:
                        understood.append("⏱️ Duur: **Hele dag**")
                    else:
                        understood.append(f"⏱️ Duur: **{parsed.duration_minutes} minuten**")
                if parsed.recurrence:
                    understood.append(f"🔁 Herhaling: **{parsed.recurrence}**")

                if understood:
                    embed.add_field(
                        name="✅ Begrepen",
                        value="\n".join(understood),
                        inline=False
                    )

                embed.add_field(
                    name="💡 Tip",
                    value="Probeer iets als:\n`meeting morgen 14:00 2u`\n`tandarts vrijdag 10:30 30m`\n`lunch 25-12 12:00`",
                    inline=False
                )

                await interaction.followup.send(embed=embed, ephemeral=True)
                return

            # Convert to datetime
            start_time = parsed_event_to_datetime(parsed, self.timezone)
            if not start_time:
                await interaction.followup.send(
                    embed=create_error_embed("Kon datum/tijd niet verwerken."),
                    ephemeral=True
                )
                return

            # Handle all-day events
            all_day = parsed.duration_minutes == -1
            if all_day:
                duration_minutes = 24 * 60
            else:
                duration_minutes = parsed.duration_minutes or 60

            end_time = start_time + timedelta(minutes=duration_minutes)

            # Parse recurrence
            rrule = None
            if parsed.recurrence:
                recurrence = self.recurrence_engine.parse_recurrence(parsed.recurrence)
                if recurrence:
                    rrule = self.recurrence_engine.build_rrule(recurrence)

            # Create event
            async with get_session() as session:
                service = CalendarService(session)
                event = await service.create_event(
                    owner_id=str(interaction.user.id),
                    title=parsed.title,
                    start_time=start_time,
                    end_time=end_time,
                    timezone=self.timezone,
                    all_day=all_day,
                    rrule=rrule,
                )
                await session.commit()

            # Send success response
            embed = create_event_embed(event, self.timezone, "✅ Toegevoegd: ")
            embed.set_footer(text=f"Aangemaakt met: \"{text}\"")
            await interaction.followup.send(embed=embed)

        except Exception as e:
            logger.exception(f"Error in natural add: {e}")
            await interaction.followup.send(
                embed=create_error_embed(f"Kon event niet toevoegen: {str(e)}"),
                ephemeral=True
            )

    async def _handle_day(
        self,
        interaction: discord.Interaction,
        date: datetime,
        label: str
    ):
        """Handle day view commands."""
        await interaction.response.defer()

        async with get_session() as session:
            service = CalendarService(session)
            events = await service.get_events_for_day(
                str(interaction.user.id),
                date,
                self.timezone
            )

        embed = create_event_list_embed(events, f"📅 {label}", self.timezone)
        await interaction.followup.send(embed=embed)

    async def _handle_week(self, interaction: discord.Interaction):
        """Handle /week command."""
        await interaction.response.defer()

        # Get start of week (Monday)
        now = now_in_timezone(self.timezone)
        days_since_monday = now.weekday()
        start_of_week = now - timedelta(days=days_since_monday)
        start_of_week = start_of_week.replace(hour=0, minute=0, second=0, microsecond=0)

        async with get_session() as session:
            service = CalendarService(session)
            events = await service.get_events_for_week(
                str(interaction.user.id),
                timezone=self.timezone
            )

        embed = create_week_embed(events, start_of_week, self.timezone)
        await interaction.followup.send(embed=embed)

    async def _handle_month(self, interaction: discord.Interaction, maand: Optional[str]):
        """Handle /month command."""
        await interaction.response.defer()

        now = now_in_timezone(self.timezone)
        year = now.year
        month = now.month

        # Parse month if provided
        if maand:
            maand_lower = maand.lower().strip()
            month_names = {
                'januari': 1, 'jan': 1, '1': 1, '01': 1,
                'februari': 2, 'feb': 2, '2': 2, '02': 2,
                'maart': 3, 'mrt': 3, '3': 3, '03': 3,
                'april': 4, 'apr': 4, '4': 4, '04': 4,
                'mei': 5, '5': 5, '05': 5,
                'juni': 6, 'jun': 6, '6': 6, '06': 6,
                'juli': 7, 'jul': 7, '7': 7, '07': 7,
                'augustus': 8, 'aug': 8, '8': 8, '08': 8,
                'september': 9, 'sep': 9, '9': 9, '09': 9,
                'oktober': 10, 'okt': 10, '10': 10,
                'november': 11, 'nov': 11, '11': 11,
                'december': 12, 'dec': 12, '12': 12,
            }
            if maand_lower in month_names:
                month = month_names[maand_lower]
            else:
                await interaction.followup.send(
                    embed=create_error_embed(f"Ongeldige maand: '{maand}'"),
                    ephemeral=True
                )
                return

        # Get events for the month
        from datetime import date
        import calendar as cal

        first_day = date(year, month, 1)
        last_day = date(year, month, cal.monthrange(year, month)[1])

        tz = get_timezone(self.timezone)
        start_dt = tz.localize(datetime(year, month, 1, 0, 0, 0))
        end_dt = tz.localize(datetime(year, month, last_day.day, 23, 59, 59))

        async with get_session() as session:
            service = CalendarService(session)
            events = await service.get_events_in_range(
                str(interaction.user.id),
                start_dt,
                end_dt,
                self.timezone
            )

        embed = create_month_embed(events, year, month, self.timezone)
        await interaction.followup.send(embed=embed)

    async def _handle_year(self, interaction: discord.Interaction, jaar: Optional[int]):
        """Handle /year command."""
        await interaction.response.defer()

        now = now_in_timezone(self.timezone)
        year = jaar if jaar else now.year

        # Get events for each month
        events_by_month = {}

        async with get_session() as session:
            service = CalendarService(session)
            tz = get_timezone(self.timezone)

            for month in range(1, 13):
                import calendar as cal
                last_day = cal.monthrange(year, month)[1]

                start_dt = tz.localize(datetime(year, month, 1, 0, 0, 0))
                end_dt = tz.localize(datetime(year, month, last_day, 23, 59, 59))

                events = await service.get_events_in_range(
                    str(interaction.user.id),
                    start_dt,
                    end_dt,
                    self.timezone
                )
                events_by_month[month] = len(events)

        embed = create_year_embed(events_by_month, year)
        await interaction.followup.send(embed=embed)

    async def _handle_day_detail(self, interaction: discord.Interaction, date: datetime):
        """Handle /day command with detailed view."""
        await interaction.response.defer()

        async with get_session() as session:
            service = CalendarService(session)
            events = await service.get_events_for_day(
                str(interaction.user.id),
                date,
                self.timezone
            )

        embed = create_day_embed(events, date, self.timezone)
        await interaction.followup.send(embed=embed)

    async def _handle_clear_messages(
        self,
        interaction: discord.Interaction,
        aantal: Optional[int]
    ):
        """Handle /clear command - deletes messages in the channel."""
        # Check permissions
        if not interaction.user.guild_permissions.manage_messages:
            await interaction.response.send_message(
                embed=create_error_embed("Je hebt geen rechten om berichten te verwijderen.\nJe hebt de 'Berichten beheren' permissie nodig."),
                ephemeral=True
            )
            return

        # Validate amount
        if aantal is None:
            aantal = 100
        aantal = max(1, min(100, aantal))  # Clamp between 1 and 100

        await interaction.response.defer(ephemeral=True)

        try:
            # Delete messages
            channel = interaction.channel
            deleted = await channel.purge(limit=aantal + 1)  # +1 to include the command itself

            # Send confirmation (ephemeral so it doesn't get deleted)
            await interaction.followup.send(
                embed=create_success_embed(f"🧹 **{len(deleted)}** berichten verwijderd!"),
                ephemeral=True
            )

        except discord.Forbidden:
            await interaction.followup.send(
                embed=create_error_embed("Ik heb geen rechten om berichten te verwijderen in dit kanaal."),
                ephemeral=True
            )
        except discord.HTTPException as e:
            # Messages older than 14 days can't be bulk deleted
            if "older than 14 days" in str(e).lower() or e.code == 50034:
                await interaction.followup.send(
                    embed=create_error_embed("Kan berichten ouder dan 14 dagen niet bulk verwijderen.\nProbeer een kleiner aantal."),
                    ephemeral=True
                )
            else:
                await interaction.followup.send(
                    embed=create_error_embed(f"Fout bij verwijderen: {str(e)}"),
                    ephemeral=True
                )

    async def _handle_edit(
        self,
        interaction: discord.Interaction,
        event_id: str,
        titel: Optional[str],
        datum: Optional[str],
        tijd: Optional[str],
        duur: Optional[str],
        notities: Optional[str]
    ):
        """Handle /edit command."""
        if not self._check_permission(interaction):
            await interaction.response.send_message(
                embed=create_error_embed("Je hebt geen rechten voor dit commando."),
                ephemeral=True
            )
            return

        await interaction.response.defer()

        async with get_session() as session:
            service = CalendarService(session)

            # Find event
            event = await service.get_event_by_short_id(
                event_id,
                str(interaction.user.id)
            )

            if not event:
                await interaction.followup.send(
                    embed=create_error_embed(f"Event `{event_id}` niet gevonden."),
                    ephemeral=True
                )
                return

            # Build updates
            updates = {}

            if titel:
                updates['title'] = titel
            if notities is not None:
                updates['description'] = notities
            if datum or tijd:
                current_start = from_utc(event.start_time, self.timezone)
                new_date = datum or current_start.strftime('%Y-%m-%d')
                new_time = tijd or current_start.strftime('%H:%M')
                new_start = parse_datetime(new_date, new_time, self.timezone)
                if new_start:
                    duration = event.end_time - event.start_time
                    updates['start_time'] = new_start
                    updates['end_time'] = new_start + duration
            if duur:
                duration_min = parse_duration(duur)
                if duration_min:
                    # Get current start in local time, add duration
                    # This ensures consistent timezone handling through update_event
                    current_start_local = from_utc(event.start_time, self.timezone)
                    updates['end_time'] = current_start_local + timedelta(minutes=duration_min)

            if not updates:
                await interaction.followup.send(
                    embed=create_error_embed("Geen wijzigingen opgegeven."),
                    ephemeral=True
                )
                return

            event = await service.update_event(
                event.id,
                str(interaction.user.id),
                **updates
            )
            await session.commit()

        embed = create_event_embed(event, self.timezone, "✏️ Bijgewerkt: ")
        await interaction.followup.send(embed=embed)

    async def _handle_delete(self, interaction: discord.Interaction, event_id: str):
        """Handle /del command with confirmation and undo support."""
        if not self._check_permission(interaction):
            await interaction.response.send_message(
                embed=create_error_embed("Je hebt geen rechten voor dit commando."),
                ephemeral=True
            )
            return

        async with get_session() as session:
            service = CalendarService(session)
            event = await service.get_event_by_short_id(
                event_id,
                str(interaction.user.id)
            )

            if not event:
                await interaction.response.send_message(
                    embed=create_error_embed(f"Event `{event_id}` niet gevonden."),
                    ephemeral=True
                )
                return

            # Store complete event info for potential undo
            event_data = {
                'title': event.title,
                'description': event.description,
                'location': event.location,
                'start_time': event.start_time,
                'end_time': event.end_time,
                'all_day': event.all_day,
                'timezone': event.timezone,
                'rrule': event.rrule,
                'tags': event.tags,
                'color': event.color,
                'created_by': event.created_by,
            }
            event_title = event.title
            event_db_id = event.id
            has_series = bool(event.rrule)

        # Show confirmation
        view = DeleteConfirmView(event_db_id, event_title, has_series)

        embed = discord.Embed(
            title="🗑️ Event Verwijderen?",
            description=f"Weet je zeker dat je **{event_title}** wilt verwijderen?",
            color=Colors.WARNING
        )

        if has_series:
            embed.add_field(
                name="📅 Herhalend event",
                value="Dit is een herhalend event. Je kunt alleen dit event of de hele serie verwijderen.",
                inline=False
            )

        await interaction.response.send_message(embed=embed, view=view, ephemeral=True)

        # Wait for response
        await view.wait()

        # Handle timeout (no button was pressed)
        if view.interaction is None:
            await interaction.edit_original_response(
                embed=create_info_embed("⏱️ Tijd verstreken. Verwijdering geannuleerd."),
                view=None
            )
            return

        # Handle cancel (already handled in button callback, just return)
        if view.result is None:
            return

        # Delete
        try:
            user_id = str(interaction.user.id)

            async with get_session() as session:
                service = CalendarService(session)
                await service.delete_event(
                    event_db_id,
                    user_id,
                    delete_series=(view.result == "series")
                )
                await session.commit()

            # Store in undo cache (only for single event deletes, not series)
            if view.result != "series":
                self._undo_cache[user_id] = {
                    'event_data': event_data,
                    'deleted_at': now_utc_naive(),
                }

            # Create undo callback
            async def undo_callback(undo_interaction: discord.Interaction) -> bool:
                return await self._restore_deleted_event(undo_interaction, user_id)

            # Create undo view (only for single deletes)
            if view.result != "series":
                undo_view = UndoDeleteView(undo_callback, timeout=60.0)

                embed = discord.Embed(
                    title="✅ Verwijderd",
                    description=f"**{event_title}** is verwijderd.",
                    color=Colors.SUCCESS
                )
                embed.set_footer(text="Je hebt 60 seconden om dit ongedaan te maken")

                await interaction.edit_original_response(embed=embed, view=undo_view)
            else:
                embed = create_success_embed(f"Serie **{event_title}** verwijderd.")
                await interaction.edit_original_response(embed=embed, view=None)

        except Exception as e:
            logger.exception(f"Error deleting event: {e}")
            await interaction.edit_original_response(
                embed=create_error_embed(f"Kon event niet verwijderen: {str(e)}"),
                view=None
            )

    async def _restore_deleted_event(self, interaction: discord.Interaction, user_id: str) -> bool:
        """Restore a recently deleted event from the undo cache."""
        try:
            # Check if we have cached data for this user
            if user_id not in self._undo_cache:
                return False

            cached = self._undo_cache[user_id]
            event_data = cached['event_data']
            deleted_at = cached['deleted_at']

            # Check if it's still within the undo window (60 seconds)
            if (now_utc_naive() - deleted_at).total_seconds() > 65:
                del self._undo_cache[user_id]
                return False

            # Recreate the event
            async with get_session() as session:
                service = CalendarService(session)
                event = await service.create_event(
                    owner_id=user_id,
                    title=event_data['title'],
                    start_time=event_data['start_time'],
                    end_time=event_data['end_time'],
                    timezone=event_data['timezone'],
                    description=event_data['description'],
                    location=event_data['location'],
                    all_day=event_data['all_day'],
                    rrule=event_data['rrule'],
                    tags=event_data['tags'],
                    color=event_data['color'],
                    create_reminder=False,  # Don't recreate reminders
                )
                await session.commit()

            # Clear the cache
            del self._undo_cache[user_id]

            # Update the message
            embed = discord.Embed(
                title="↩️ Hersteld",
                description=f"**{event_data['title']}** is hersteld.",
                color=Colors.SUCCESS
            )
            await interaction.edit_original_response(embed=embed, view=None)

            return True

        except Exception as e:
            logger.exception(f"Error restoring event: {e}")
            return False

    async def _handle_search(self, interaction: discord.Interaction, query: str):
        """Handle /search command with smart date/time awareness."""
        await interaction.response.defer()

        # Parse the search query
        parsed = parse_smart_search(query, self.timezone)

        async with get_session() as session:
            service = CalendarService(session)

            # Use smart search if we have filters, otherwise simple search
            if parsed.has_date_filter or parsed.has_time_filter or parsed.keywords:
                events = await service.smart_search_events(
                    owner_id=str(interaction.user.id),
                    keywords=parsed.keywords,
                    date_from=parsed.date_from,
                    date_to=parsed.date_to,
                    time_from=parsed.time_from,
                    time_to=parsed.time_to,
                    timezone=self.timezone,
                    limit=30
                )
            else:
                # Fallback to simple title search
                events = await service.search_events(
                    str(interaction.user.id),
                    query,
                    limit=20
                )

        if not events:
            # Build helpful "no results" message
            embed = discord.Embed(
                title=f"🔍 Geen resultaten",
                description=f"Geen events gevonden voor '{query}'.",
                color=Colors.INFO
            )

            # Show what filters were applied
            filters = []
            if parsed.keywords:
                filters.append(f"🔤 Zoekwoorden: {', '.join(parsed.keywords)}")
            if parsed.date_from and parsed.date_to:
                if parsed.date_from == parsed.date_to:
                    filters.append(f"📅 Datum: {parsed.date_from.strftime('%d-%m-%Y')}")
                else:
                    filters.append(f"📅 Periode: {parsed.date_from.strftime('%d-%m')} t/m {parsed.date_to.strftime('%d-%m')}")
            if parsed.time_from and parsed.time_to:
                filters.append(f"🕐 Tijd: {parsed.time_from[0]:02d}:{parsed.time_from[1]:02d} - {parsed.time_to[0]:02d}:{parsed.time_to[1]:02d}")

            if filters:
                embed.add_field(name="Toegepaste filters", value="\n".join(filters), inline=False)

            await interaction.followup.send(embed=embed, ephemeral=True)
            return

        # Build title showing what was searched
        title_parts = ["🔍"]
        if parsed.keywords:
            title_parts.append(f"'{' '.join(parsed.keywords)}'")
        if parsed.date_from and parsed.date_to:
            if parsed.date_from == parsed.date_to:
                title_parts.append(f"op {parsed.date_from.strftime('%d-%m')}")
            else:
                title_parts.append(f"{parsed.date_from.strftime('%d-%m')} t/m {parsed.date_to.strftime('%d-%m')}")
        if not parsed.keywords and not parsed.date_from:
            title_parts.append(f"'{query}'")

        title = " ".join(title_parts)

        embed = create_event_list_embed(
            events,
            title,
            self.timezone,
            show_date=True
        )
        embed.set_footer(text=f"{len(events)} resultaten")
        await interaction.followup.send(embed=embed)

    async def _handle_ical_add(self, interaction: discord.Interaction, url: str, naam: str):
        """Handle /ical add command."""
        if not self._check_permission(interaction):
            await interaction.response.send_message(
                embed=create_error_embed("Je hebt geen rechten voor dit commando."),
                ephemeral=True
            )
            return

        await interaction.response.defer()

        try:
            async with get_session() as session:
                source_service = ICalSourceService(session)
                source = await source_service.add_source(
                    owner_id=str(interaction.user.id),
                    url=url,
                    name=naam,
                    sync_interval=settings.ical_sync_interval
                )

                # Initial sync
                sync_service = ICalSyncService(session)
                result = await sync_service.sync_source(
                    source,
                    lookahead_days=settings.ical_lookahead_days
                )

                await session.commit()

            embed = create_success_embed(
                f"**{naam}** toegevoegd!\n"
                f"📥 {result.get('created', 0)} events geïmporteerd\n"
                f"ID: `{source.id[:8]}`"
            )
            await interaction.followup.send(embed=embed)

        except ValueError as e:
            await interaction.followup.send(
                embed=create_error_embed(str(e)),
                ephemeral=True
            )

    async def _handle_ical_list(self, interaction: discord.Interaction):
        """Handle /ical list command."""
        await interaction.response.defer()

        async with get_session() as session:
            source_service = ICalSourceService(session)
            sources = await source_service.get_user_sources(str(interaction.user.id))

        if not sources:
            await interaction.followup.send(
                embed=create_info_embed("Geen iCal bronnen geconfigureerd."),
                ephemeral=True
            )
            return

        embed = discord.Embed(title="📥 iCal Bronnen", color=Colors.CALENDAR)

        for source in sources:
            status = "✅" if source.enabled else "⏸️"
            sync_info = ""
            if source.last_sync:
                sync_info = f"\nLaatste sync: {source.last_sync.strftime('%d-%m %H:%M')}"

            embed.add_field(
                name=f"{status} {source.name}",
                value=f"📊 {source.events_count} events{sync_info}\nID: `{source.id[:8]}`",
                inline=False
            )

        await interaction.followup.send(embed=embed)

    async def _handle_ical_remove(self, interaction: discord.Interaction, source_id: str):
        """Handle /ical remove command."""
        if not self._check_permission(interaction):
            await interaction.response.send_message(
                embed=create_error_embed("Je hebt geen rechten voor dit commando."),
                ephemeral=True
            )
            return

        await interaction.response.defer()

        async with get_session() as session:
            source_service = ICalSourceService(session)
            source = await source_service.get_source_by_short_id(
                source_id,
                str(interaction.user.id)
            )

            if not source:
                await interaction.followup.send(
                    embed=create_error_embed(f"iCal bron `{source_id}` niet gevonden."),
                    ephemeral=True
                )
                return

            name = source.name
            await source_service.delete_source(source.id, str(interaction.user.id))
            await session.commit()

        await interaction.followup.send(
            embed=create_success_embed(f"iCal bron **{name}** verwijderd.")
        )

    async def _handle_ical_sync(self, interaction: discord.Interaction, source_id: Optional[str]):
        """Handle /ical sync command."""
        await interaction.response.defer()

        async with get_session() as session:
            sync_service = ICalSyncService(session)

            if source_id:
                source_srv = ICalSourceService(session)
                source = await source_srv.get_source_by_short_id(
                    source_id,
                    str(interaction.user.id)
                )

                if not source:
                    await interaction.followup.send(
                        embed=create_error_embed(f"iCal bron `{source_id}` niet gevonden."),
                        ephemeral=True
                    )
                    return

                result = await sync_service.sync_source(
                    source,
                    lookahead_days=settings.ical_lookahead_days
                )
                await session.commit()

                if 'error' in result:
                    await interaction.followup.send(
                        embed=create_error_embed(f"Sync mislukt: {result['error']}"),
                        ephemeral=True
                    )
                else:
                    await interaction.followup.send(
                        embed=create_success_embed(
                            f"**{source.name}** gesynchroniseerd\n"
                            f"📥 {result['created']} nieuw\n"
                            f"✏️ {result['updated']} bijgewerkt\n"
                            f"🗑️ {result['deleted']} verwijderd"
                        )
                    )
            else:
                result = await sync_service.sync_all_sources(
                    str(interaction.user.id),
                    lookahead_days=settings.ical_lookahead_days
                )
                await session.commit()

                await interaction.followup.send(
                    embed=create_success_embed(
                        f"{result['sources']} bronnen gesynchroniseerd\n"
                        f"📥 {result['created']} nieuw\n"
                        f"✏️ {result['updated']} bijgewerkt\n"
                        f"🗑️ {result['deleted']} verwijderd"
                    )
                )

    # =========================================================================
    # SHARING HANDLERS
    # =========================================================================

    async def _handle_share_add(
        self,
        interaction: discord.Interaction,
        user: discord.User,
        permission: str
    ):
        """Handle /share add command."""
        if user.id == interaction.user.id:
            await interaction.response.send_message(
                embed=create_error_embed("Je kunt niet met jezelf delen!"),
                ephemeral=True
            )
            return

        await interaction.response.defer()

        async with get_session() as session:
            service = CalendarService(session)
            sharing = SharingService(session)

            # Get user's default calendar
            calendar = await service.get_default_calendar(str(interaction.user.id))
            if not calendar:
                await interaction.followup.send(
                    embed=create_error_embed("Je hebt nog geen kalender."),
                    ephemeral=True
                )
                return

            share = await sharing.share_calendar(
                calendar_id=calendar.id,
                owner_id=str(interaction.user.id),
                target_user_id=str(user.id),
                permission=permission
            )
            await session.commit()

        if share:
            perm_text = "bekijken" if permission == "view" else "bewerken"
            embed = discord.Embed(
                title="✅ Kalender gedeeld",
                description=f"**{user.display_name}** kan nu je kalender {perm_text}.",
                color=Colors.SUCCESS
            )
            await interaction.followup.send(embed=embed)
        else:
            await interaction.followup.send(
                embed=create_error_embed("Kon kalender niet delen."),
                ephemeral=True
            )

    async def _handle_share_remove(self, interaction: discord.Interaction, user: discord.User):
        """Handle /share remove command."""
        await interaction.response.defer()

        async with get_session() as session:
            service = CalendarService(session)
            sharing = SharingService(session)

            calendar = await service.get_default_calendar(str(interaction.user.id))
            if not calendar:
                await interaction.followup.send(
                    embed=create_error_embed("Je hebt nog geen kalender."),
                    ephemeral=True
                )
                return

            success = await sharing.unshare_calendar(
                calendar_id=calendar.id,
                owner_id=str(interaction.user.id),
                target_user_id=str(user.id)
            )
            await session.commit()

        if success:
            embed = discord.Embed(
                title="✅ Toegang verwijderd",
                description=f"**{user.display_name}** heeft geen toegang meer tot je kalender.",
                color=Colors.SUCCESS
            )
            await interaction.followup.send(embed=embed)
        else:
            await interaction.followup.send(
                embed=create_error_embed("Kon toegang niet verwijderen."),
                ephemeral=True
            )

    async def _handle_share_list(self, interaction: discord.Interaction):
        """Handle /share list command."""
        await interaction.response.defer()

        async with get_session() as session:
            service = CalendarService(session)
            sharing = SharingService(session)

            calendar = await service.get_default_calendar(str(interaction.user.id))
            if not calendar:
                await interaction.followup.send(
                    embed=create_info_embed("Je hebt nog geen kalender."),
                    ephemeral=True
                )
                return

            shares = await sharing.get_calendar_shares(calendar.id, str(interaction.user.id))

        if not shares:
            embed = discord.Embed(
                title="👥 Kalender delen",
                description="Je kalender is nog niet gedeeld met anderen.\n\nGebruik `/share add @gebruiker` om te delen.",
                color=Colors.CALENDAR
            )
        else:
            embed = discord.Embed(
                title="👥 Gedeeld met",
                color=Colors.CALENDAR
            )

            lines = []
            for share in shares:
                perm_emoji = "👁️" if share.permission == "view" else "✏️"
                lines.append(f"{perm_emoji} <@{share.user_id}>")

            embed.description = "\n".join(lines)

        await interaction.followup.send(embed=embed)

    async def _handle_shared_with_me(self, interaction: discord.Interaction):
        """Handle /share shared command."""
        await interaction.response.defer()

        async with get_session() as session:
            sharing = SharingService(session)
            shared = await sharing.get_shared_calendars(str(interaction.user.id))

        if not shared:
            embed = discord.Embed(
                title="📅 Gedeelde kalenders",
                description="Er zijn nog geen kalenders met jou gedeeld.",
                color=Colors.CALENDAR
            )
        else:
            embed = discord.Embed(
                title="📅 Gedeelde kalenders",
                color=Colors.CALENDAR
            )

            lines = []
            for calendar, permission in shared:
                perm_emoji = "👁️" if permission == "view" else "✏️"
                lines.append(f"{perm_emoji} **{calendar.name}** (van <@{calendar.owner_id}>)")

            embed.description = "\n".join(lines)

        await interaction.followup.send(embed=embed)

    # =========================================================================
    # CATEGORY HANDLERS
    # =========================================================================

    async def _handle_category_list(self, interaction: discord.Interaction):
        """Handle /category list command."""
        await interaction.response.defer()

        async with get_session() as session:
            cat_service = CategoryService(session)
            categories = await cat_service.get_or_create_defaults(str(interaction.user.id))
            await session.commit()

        embed = discord.Embed(
            title="🏷️ Je categorieën",
            color=Colors.CALENDAR
        )

        lines = []
        for cat in categories:
            # Show color as a colored square using Unicode
            lines.append(f"{cat.emoji} **{cat.name}** `{cat.color}`")

        embed.description = "\n".join(lines) if lines else "Geen categorieën."
        embed.set_footer(text="Gebruik /category add om een nieuwe toe te voegen")

        await interaction.followup.send(embed=embed)

    async def _handle_category_add(
        self,
        interaction: discord.Interaction,
        naam: str,
        kleur: str,
        emoji: str
    ):
        """Handle /category add command."""
        # Validate color
        if not kleur.startswith("#") or len(kleur) != 7:
            await interaction.response.send_message(
                embed=create_error_embed("Ongeldige kleur. Gebruik hex formaat zoals #ff5733"),
                ephemeral=True
            )
            return

        await interaction.response.defer()

        async with get_session() as session:
            cat_service = CategoryService(session)

            # Check if already exists
            existing = await cat_service.get_category_by_name(naam, str(interaction.user.id))
            if existing:
                await interaction.followup.send(
                    embed=create_error_embed(f"Categorie '{naam}' bestaat al."),
                    ephemeral=True
                )
                return

            category = await cat_service.create_category(
                user_id=str(interaction.user.id),
                name=naam,
                color=kleur,
                emoji=emoji
            )
            await session.commit()

        embed = discord.Embed(
            title="✅ Categorie aangemaakt",
            description=f"{emoji} **{naam}**",
            color=int(kleur[1:], 16)
        )
        await interaction.followup.send(embed=embed)

    async def _handle_category_remove(self, interaction: discord.Interaction, naam: str):
        """Handle /category remove command."""
        await interaction.response.defer()

        async with get_session() as session:
            cat_service = CategoryService(session)

            category = await cat_service.get_category_by_name(naam, str(interaction.user.id))
            if not category:
                await interaction.followup.send(
                    embed=create_error_embed(f"Categorie '{naam}' niet gevonden."),
                    ephemeral=True
                )
                return

            await cat_service.delete_category(category.id, str(interaction.user.id))
            await session.commit()

        embed = discord.Embed(
            title="✅ Categorie verwijderd",
            description=f"**{naam}** is verwijderd.",
            color=Colors.SUCCESS
        )
        await interaction.followup.send(embed=embed)

    # =========================================================================
    # CONFLICT DETECTION HANDLERS
    # =========================================================================

    async def _handle_conflicts(self, interaction: discord.Interaction, datum: Optional[str]):
        """Handle /conflicts command."""
        await interaction.response.defer()

        # Parse date
        if datum:
            target_date = parse_datetime(datum, "00:00", self.timezone)
            if not target_date:
                await interaction.followup.send(
                    embed=create_error_embed("Kon datum niet herkennen."),
                    ephemeral=True
                )
                return
        else:
            target_date = now_in_timezone(self.timezone)

        async with get_session() as session:
            service = CalendarService(session)
            events = await service.get_events_for_day(
                str(interaction.user.id),
                target_date,
                self.timezone
            )

        if len(events) < 2:
            embed = discord.Embed(
                title="✅ Geen conflicten",
                description=f"Je hebt geen overlappende events op {target_date.strftime('%d-%m-%Y')}.",
                color=Colors.SUCCESS
            )
            await interaction.followup.send(embed=embed)
            return

        # Find conflicts
        conflicts = []
        for i, event1 in enumerate(events):
            for event2 in events[i+1:]:
                # Check overlap
                if event1.start_time < event2.end_time and event1.end_time > event2.start_time:
                    conflicts.append((event1, event2))

        if not conflicts:
            embed = discord.Embed(
                title="✅ Geen conflicten",
                description=f"Je hebt geen overlappende events op {target_date.strftime('%d-%m-%Y')}.",
                color=Colors.SUCCESS
            )
        else:
            embed = discord.Embed(
                title=f"⚠️ {len(conflicts)} conflict(en) gevonden",
                color=Colors.WARNING
            )

            lines = []
            for event1, event2 in conflicts[:10]:  # Limit to 10
                t1 = from_utc(event1.start_time, self.timezone).strftime('%H:%M')
                t2 = from_utc(event2.start_time, self.timezone).strftime('%H:%M')
                lines.append(f"• **{event1.title}** ({t1}) ↔️ **{event2.title}** ({t2})")

            embed.description = "\n".join(lines)

        await interaction.followup.send(embed=embed)

    async def _handle_free_slots(
        self,
        interaction: discord.Interaction,
        datum: Optional[str],
        duur: str
    ):
        """Handle /free command."""
        await interaction.response.defer()

        # Parse duration
        duration = parse_duration(duur) or 60

        # Parse date
        if datum:
            target_date = parse_datetime(datum, "00:00", self.timezone)
            if not target_date:
                await interaction.followup.send(
                    embed=create_error_embed("Kon datum niet herkennen."),
                    ephemeral=True
                )
                return
        else:
            target_date = now_in_timezone(self.timezone)

        async with get_session() as session:
            service = CalendarService(session)
            free_slots = await service.find_free_slots(
                owner_id=str(interaction.user.id),
                date=target_date,
                duration_minutes=duration,
                start_hour=9,
                end_hour=18,
                timezone=self.timezone
            )

        date_str = target_date.strftime('%d-%m-%Y')

        if not free_slots:
            embed = discord.Embed(
                title=f"📅 Vrije tijd op {date_str}",
                description=f"Geen vrije slots van {duration} minuten gevonden tussen 09:00-18:00.",
                color=Colors.WARNING
            )
        else:
            embed = discord.Embed(
                title=f"📅 Vrije tijd op {date_str}",
                description=f"Slots van minimaal {duration} minuten:",
                color=Colors.SUCCESS
            )

            lines = []
            for start, end in free_slots[:10]:
                start_local = from_utc(start, self.timezone)
                end_local = from_utc(end, self.timezone)
                gap = int((end - start).total_seconds() / 60)
                lines.append(f"🕐 **{start_local.strftime('%H:%M')}** - **{end_local.strftime('%H:%M')}** ({gap} min)")

            embed.add_field(name="Beschikbaar", value="\n".join(lines), inline=False)

        await interaction.followup.send(embed=embed)

    # =========================================================================
    # PREFERENCES HANDLERS
    # =========================================================================

    async def _handle_prefs_show(self, interaction: discord.Interaction):
        """Handle /prefs show command."""
        await interaction.response.defer(ephemeral=True)

        async with get_session() as session:
            prefs_service = PreferencesService(session)
            prefs = await prefs_service.get_or_create(str(interaction.user.id))
            await session.commit()

        embed = discord.Embed(
            title="⚙️ Je instellingen",
            color=Colors.CALENDAR
        )

        embed.add_field(
            name="🌍 Tijdzone",
            value=prefs.timezone,
            inline=True
        )

        digest_status = "✅ Aan" if prefs.daily_digest_enabled else "❌ Uit"
        embed.add_field(
            name="📬 Dagelijkse samenvatting",
            value=f"{digest_status} ({prefs.daily_digest_time})",
            inline=True
        )

        embed.add_field(
            name="⏰ Standaard herinnering",
            value=f"{prefs.default_reminder_minutes} minuten",
            inline=True
        )

        time_format = "24-uurs" if prefs.time_format == "24h" else "12-uurs"
        embed.add_field(
            name="🕐 Tijdformaat",
            value=time_format,
            inline=True
        )

        await interaction.followup.send(embed=embed, ephemeral=True)

    async def _handle_prefs_digest(
        self,
        interaction: discord.Interaction,
        enabled: bool,
        tijd: str
    ):
        """Handle /prefs digest command."""
        # Validate time format
        import re
        if not re.match(r'^([01]?[0-9]|2[0-3]):[0-5][0-9]$', tijd):
            await interaction.response.send_message(
                embed=create_error_embed("Ongeldige tijd. Gebruik HH:MM formaat."),
                ephemeral=True
            )
            return

        await interaction.response.defer(ephemeral=True)

        async with get_session() as session:
            prefs_service = PreferencesService(session)
            await prefs_service.update(
                str(interaction.user.id),
                daily_digest_enabled=enabled,
                daily_digest_time=tijd
            )
            await session.commit()

        if enabled:
            embed = discord.Embed(
                title="✅ Dagelijkse samenvatting ingeschakeld",
                description=f"Je ontvangt elke dag om **{tijd}** een DM met je agenda.",
                color=Colors.SUCCESS
            )
        else:
            embed = discord.Embed(
                title="✅ Dagelijkse samenvatting uitgeschakeld",
                description="Je ontvangt geen dagelijkse samenvattingen meer.",
                color=Colors.SUCCESS
            )

        await interaction.followup.send(embed=embed, ephemeral=True)

    async def _handle_prefs_timezone(self, interaction: discord.Interaction, timezone: str):
        """Handle /prefs timezone command."""
        import pytz

        # Validate timezone
        try:
            pytz.timezone(timezone)
        except pytz.UnknownTimeZoneError:
            await interaction.response.send_message(
                embed=create_error_embed(f"Onbekende tijdzone '{timezone}'.\nVoorbeelden: Europe/Amsterdam, America/New_York"),
                ephemeral=True
            )
            return

        await interaction.response.defer(ephemeral=True)

        async with get_session() as session:
            prefs_service = PreferencesService(session)
            await prefs_service.update(
                str(interaction.user.id),
                timezone=timezone
            )
            await session.commit()

        embed = discord.Embed(
            title="✅ Tijdzone bijgewerkt",
            description=f"Je tijdzone is nu **{timezone}**.",
            color=Colors.SUCCESS
        )
        await interaction.followup.send(embed=embed, ephemeral=True)

    async def _handle_help(self, interaction: discord.Interaction):
        """Handle /help command."""
        embed = discord.Embed(
            title="📅 Calendar Bot Help",
            color=Colors.CALENDAR
        )

        embed.add_field(
            name="📝 Events Toevoegen",
            value=(
                "`/nieuw <tekst>` - Natuurlijke taal (bijv: 'meeting morgen 14:00 2u')\n"
                "`/add` - Event toevoegen met parameters\n"
                "`/quick` - Snel toevoegen met formulier"
            ),
            inline=False
        )

        embed.add_field(
            name="📅 Events Bekijken",
            value=(
                "`/today` `/vandaag` - Vandaag\n"
                "`/tomorrow` `/morgen` - Morgen\n"
                "`/week` - Week overzicht\n"
                "`/month` `/maand` - Maand kalender\n"
                "`/search <query>` - Slim zoeken"
            ),
            inline=False
        )

        embed.add_field(
            name="✏️ Events Beheren",
            value=(
                "`/edit <id>` - Event bewerken\n"
                "`/del <id>` - Event verwijderen (met undo!)"
            ),
            inline=False
        )

        embed.add_field(
            name="🔍 Conflict & Beschikbaarheid",
            value=(
                "`/conflicts [datum]` - Check dubbele afspraken\n"
                "`/free [datum] [duur]` - Vind vrije tijdslots"
            ),
            inline=False
        )

        embed.add_field(
            name="👥 Delen",
            value=(
                "`/share add @user` - Deel kalender\n"
                "`/share list` - Toon wie toegang heeft\n"
                "`/share shared` - Kalenders gedeeld met jou"
            ),
            inline=False
        )

        embed.add_field(
            name="🏷️ Categorieën",
            value=(
                "`/category list` - Toon categorieën\n"
                "`/category add <naam>` - Nieuwe categorie"
            ),
            inline=False
        )

        embed.add_field(
            name="⚙️ Instellingen",
            value=(
                "`/prefs show` - Toon instellingen\n"
                "`/prefs digest` - Dagelijkse samenvatting\n"
                "`/prefs timezone` - Stel tijdzone in"
            ),
            inline=False
        )

        embed.add_field(
            name="📥 iCal",
            value=(
                "`/ical add <url>` - Externe kalender\n"
                "`/ical list` - Toon bronnen"
            ),
            inline=False
        )

        embed.set_footer(text="Tip: Gebruik /nieuw voor snel events toevoegen!")

        await interaction.response.send_message(embed=embed)

    # =========================================================================
    # UTILITY METHODS
    # =========================================================================

    def _check_permission(self, interaction: discord.Interaction) -> bool:
        """Check if user has permission for admin commands."""
        if not settings.allowed_users:
            return True
        return str(interaction.user.id) in settings.allowed_users

    # =========================================================================
    # LEGACY PREFIX COMMANDS (for backwards compatibility)
    # =========================================================================

    async def on_ready(self):
        """Called when the bot is ready."""
        logger.info(f'Bot connected as {self.user}')
        logger.info(f'Slash commands: enabled')

        # Send startup notification
        if settings.notification_channel_id:
            try:
                channel = self.get_channel(int(settings.notification_channel_id))
                if channel:
                    embed = discord.Embed(
                        title="✅ Calendar Bot Online",
                        description="Gebruik `/help` voor commando's.",
                        color=Colors.SUCCESS
                    )
                    await channel.send(embed=embed)
            except Exception as e:
                logger.warning(f"Could not send startup message: {e}")

    async def on_message(self, message: discord.Message):
        """Handle legacy prefix commands."""
        if message.author == self.user:
            return

        # Only handle prefix commands if they don't conflict
        if message.content.startswith('!'):
            # Suggest using slash commands
            command = message.content.split()[0].lower()
            if command in ['!add', '!today', '!tomorrow', '!week', '!del', '!edit', '!help']:
                await message.reply(
                    f"💡 **Tip:** Gebruik `/{command[1:]}` voor een betere ervaring met autocomplete!",
                    delete_after=10
                )

    # =========================================================================
    # BACKGROUND TASKS
    # =========================================================================

    @tasks.loop(minutes=1)
    async def reminder_task(self):
        """Send pending reminders with snooze buttons."""
        try:
            async with get_session() as session:
                service = CalendarService(session)
                pending = await service.get_pending_reminders(
                    now_utc_naive() + timedelta(minutes=1)
                )

                for reminder, event in pending:
                    await self._send_reminder(reminder, event)
                    await service.mark_reminder_sent(reminder.id)

                await session.commit()
        except Exception as e:
            logger.exception(f"Error in reminder task: {e}")

    @reminder_task.before_loop
    async def before_reminder_task(self):
        await self.wait_until_ready()

    @tasks.loop(minutes=15)
    async def ical_sync_task(self):
        """Sync iCal feeds periodically."""
        try:
            async with get_session() as session:
                sync_service = ICalSyncService(session)
                source_service = ICalSourceService(session)

                sources = await source_service.get_sources_due_for_sync()

                for source in sources:
                    try:
                        await sync_service.sync_source(
                            source,
                            lookahead_days=settings.ical_lookahead_days
                        )
                    except Exception as e:
                        logger.warning(f"Failed to sync {source.name}: {e}")

                await session.commit()
        except Exception as e:
            logger.exception(f"Error in iCal sync task: {e}")

    @ical_sync_task.before_loop
    async def before_ical_sync_task(self):
        await self.wait_until_ready()

    async def _send_reminder(self, reminder, event):
        """Send a reminder with snooze buttons."""
        channel_id = reminder.channel_id or settings.notification_channel_id

        if not channel_id:
            return

        try:
            channel = self.get_channel(int(channel_id))
            if not channel:
                channel = await self.fetch_channel(int(channel_id))

            if channel:
                local_start = from_utc(event.start_time, self.timezone)

                embed = discord.Embed(
                    title=f"⏰ Herinnering: {event.title}",
                    description=f"Begint om **{local_start.strftime('%H:%M')}**",
                    color=Colors.WARNING
                )

                if event.location:
                    embed.add_field(name="📍 Locatie", value=event.location, inline=True)

                mention = f"<@{reminder.user_id}>" if reminder.user_id else ""

                view = ReminderSnoozeView(event.id, snooze_callback=self._handle_snooze)
                await channel.send(content=mention, embed=embed, view=view)

        except Exception as e:
            logger.error(f"Failed to send reminder: {e}")

    async def _handle_snooze(
        self,
        event_id: str,
        minutes: int,
        user_id: int,
        channel_id: Optional[int]
    ) -> bool:
        """Handle snooze button press - create a new reminder."""
        try:
            async with get_session() as session:
                service = CalendarService(session)
                reminder = await service.snooze_reminder(
                    event_id=event_id,
                    snooze_minutes=minutes,
                    user_id=str(user_id),
                    channel_id=str(channel_id) if channel_id else None
                )
                await session.commit()
                return reminder is not None
        except Exception as e:
            logger.exception(f"Error creating snoozed reminder: {e}")
            return False


# Create bot instance
bot = CalendarBot()
