import requests
from icalendar import Calendar
from datetime import datetime
import pytz

def fetch_ical_events(url, tz):
    resp = requests.get(url, timeout=15)
    resp.raise_for_status()

    cal = Calendar.from_ical(resp.text)
    events = []

    for component in cal.walk():
        if component.name != "VEVENT":
            continue

        start = component.get("dtstart").dt
        end = component.get("dtend").dt
        summary = str(component.get("summary", "Untitled"))

        if isinstance(start, datetime):
            start = start.astimezone(tz)

        duration = int((end - start).total_seconds() / 60)

        events.append({
            "title": summary,
            "starts_at": start,
            "duration_min": duration,
        })

    return events
