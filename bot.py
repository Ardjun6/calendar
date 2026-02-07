import aiohttp
from icalendar import Calendar
from db import SessionLocal, Event, ICalSource, TZ, UTC, to_local
from models import Event, ICalSource, Base
from ical import fetch_ical_events

def ical_dt_to_utc(dtval) -> datetime:
    """
    dtval can be:
      - datetime (aware/naive)
      - date (all-day)
    We interpret naive datetimes as Europe/Amsterdam.
    """
    if hasattr(dtval, "dt"):
        dtval = dtval.dt

    if isinstance(dtval, datetime):
        if dtval.tzinfo is None:
            dt_local = TZ.localize(dtval)
            return dt_local.astimezone(UTC)
        return dtval.astimezone(UTC)

    # all-day date
    # store as 00:00 local -> UTC
    dt_local = TZ.localize(datetime(dtval.year, dtval.month, dtval.day, 0, 0))
    return dt_local.astimezone(UTC)
@bot.group(name="ical", invoke_without_command=True)
async def ical_group(ctx: commands.Context):
    await ctx.reply(
        "Gebruik:\n"
        "- `!ical add <url>`\n"
        "- `!ical add \"Naam\" <url>`\n"
        "- `!ical list`\n"
        "- `!ical del <id>`\n"
        "- `!ical sync`"
    )


@ical_group.command(name="del")
async def ical_del(ctx: commands.Context, source_id: int):
    if not user_allowed(ctx.author.id):
        return await ctx.reply("❌ Je hebt geen rechten voor deze actie.")

    db = SessionLocal()
    try:
        src = db.query(ICalSource).filter(ICalSource.id == source_id).first()
        if not src:
            return await ctx.reply("❌ iCal bron niet gevonden.")
        db.delete(src)
        db.commit()
    finally:
        db.close()

    await ctx.reply(f"🗑️ iCal bron verwijderd: `{source_id}`")

@bot.group(name="ical", invoke_without_command=True)
async def ical(ctx):
    await ctx.reply("Gebruik: `!ical add`, `!ical list`, `!ical sync`")


@ical.command(name="add")
async def ical_add(ctx, name: str, url: str):
    db = SessionLocal()
    try:
        src = ICalSource(name=name, url=url)
        db.add(src)
        db.commit()
    finally:
        db.close()

    await ctx.reply(f"✅ iCal toegevoegd: **{name}**")
@ical.command(name="list")
async def ical_list(ctx):
    db = SessionLocal()
    try:
        sources = db.query(ICalSource).all()
    finally:
        db.close()

    if not sources:
        return await ctx.reply("Geen iCal bronnen.")

    lines = ["**iCal bronnen:**"]
    for s in sources:
        lines.append(f"- `{s.id}` **{s.name}**")

    await ctx.reply("\n".join(lines))
@ical.command(name="sync")
async def ical_sync(ctx):
    db = SessionLocal()
    tz = pytz.timezone(DEFAULT_TIMEZONE)

    try:
        sources = db.query(ICalSource).all()
        added = 0

        for src in sources:
            events = fetch_ical_events(src.url, tz)

            for e in events:
                ev = Event(
                    title=e["title"],
                    starts_at=e["starts_at"],
                    duration_min=e["duration_min"],
                    source="ical",
                    source_id=src.id,
                )
                db.add(ev)
                added += 1

        db.commit()
    finally:
        db.close()

    await ctx.reply(f"🔄 iCal sync klaar — {added} events toegevoegd.")
@ical.command(name="sync")
async def ical_sync(ctx):
    db = SessionLocal()
    tz = pytz.timezone(DEFAULT_TIMEZONE)

    try:
        sources = db.query(ICalSource).all()
        added = 0

        for src in sources:
            events = fetch_ical_events(src.url, tz)

            for e in events:
                ev = Event(
                    title=e["title"],
                    starts_at=e["starts_at"],
                    duration_min=e["duration_min"],
                    source="ical",
                    source_id=src.id,
                )
                db.add(ev)
                added += 1

        db.commit()
    finally:
        db.close()

    await ctx.reply(f"🔄 iCal sync klaar — {added} events toegevoegd.")
