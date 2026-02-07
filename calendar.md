# 📅 Discord Calendar Bot

A feature-rich Discord calendar bot with slash commands, iCal integration, and REST API support for automation workflows.

## Features

- **Slash Commands** - Modern Discord slash command interface with autocomplete
- **iCal Integration** - Subscribe to external calendars (Google, Outlook, Apple, etc.)
- **Recurring Events** - Full RFC 5545 RRULE support (daily, weekly, monthly, yearly)
- **Reminders** - Automatic notifications before events with snooze options
- **REST API** - HTTP endpoints for n8n/Zapier/automation integration
- **Multi-language** - Dutch and English support
- **Timezone Aware** - Proper timezone handling (default: Europe/Amsterdam)

## Quick Start

### Prerequisites

- Python 3.11+
- PostgreSQL 14+
- Discord Bot Token

### Installation

```bash
# Clone and enter directory
cd calendar

# Create virtual environment
python -m venv venv
source venv/bin/activate  # Linux/Mac
# or: venv\Scripts\activate  # Windows

# Install dependencies
pip install -r requirements.txt

# Configure environment
cp .env.example .env
# Edit .env with your settings
```

### Environment Variables

Create a `.env` file:

```env
# Required
DISCORD_TOKEN=your_discord_bot_token
DATABASE_URL=postgresql://user:password@localhost:5432/calendar_db

# Optional - Timezone & Language
DEFAULT_TIMEZONE=Europe/Amsterdam
BOT_LANGUAGE=nl

# Optional - Notifications
NOTIFICATION_CHANNEL_ID=123456789
REMINDERS_ENABLED=true
DEFAULT_REMINDER_MINUTES=15

# Optional - Access Control
ALLOWED_USER_IDS=123456789,987654321
ALLOWED_CHANNEL_IDS=111111111,222222222

# Optional - REST API
API_ENABLED=true
API_PORT=8080
API_TOKEN=your_secret_api_token
API_WEBHOOK_SECRET=your_webhook_secret

# Optional - n8n Integration
N8N_WEBHOOK_URL=https://your-n8n.com/webhook/calendar
```

### Database Setup

```bash
# Create database
createdb calendar_db

# Run migrations
alembic upgrade head

# Or initialize directly
python scripts/init_db.py
```

### Run the Bot

```bash
# Run bot + API server
python -m src.main

# Or with Docker
docker build -t calendar-bot .
docker run -d --env-file .env -p 8080:8080 calendar-bot
```

## Commands

### Adding Events

| Command | Description | Example |
|---------|-------------|---------|
| `/add` | Add event with parameters | `/add datum:morgen tijd:14:00 titel:Meeting duur:1h` |
| `/quick` | Add event with form popup | `/quick` |

**Parameters for `/add`:**
- `datum` - Date (morgen, maandag, 15-02-2026, etc.)
- `tijd` - Time (14:00, 9u30, etc.)
- `titel` - Event title
- `duur` - Duration (1h, 30m, 1h30m) - default: 1h
- `herhaal` - Recurrence (daily, weekly, monthly, weekly@ma,wo,vr)
- `notities` - Optional notes

### Viewing Events

| Command | Description |
|---------|-------------|
| `/today` or `/vandaag` | Today's events |
| `/tomorrow` or `/morgen` | Tomorrow's events |
| `/day [datum]` | Detailed day view with time periods |
| `/week` | This week's visual calendar |
| `/month [maand]` or `/maand` | Month calendar with event grid |
| `/year [jaar]` or `/jaar` | Year overview with statistics |
| `/on <datum>` | Events on specific date |
| `/search <query>` | Search events by title |

### Managing Events

| Command | Description |
|---------|-------------|
| `/edit <id>` | Edit an event |
| `/del <id>` | Delete an event |

### Chat Management

| Command | Description |
|---------|-------------|
| `/clear [aantal]` | Delete messages in channel (1-100, default: 100) |

### iCal Integration

| Command | Description |
|---------|-------------|
| `/ical add <url>` | Subscribe to iCal calendar |
| `/ical list` | Show all iCal sources |
| `/ical remove <id>` | Remove iCal source |
| `/ical sync` | Force sync all sources |

### Other

| Command | Description |
|---------|-------------|
| `/help` | Show help information |

## Calendar Views

### Day View (`/day`)
Shows a detailed day view organized by time period:
- 🌅 **Ochtend** (Morning: 00:00-12:00)
- ☀️ **Middag** (Afternoon: 12:00-18:00)
- 🌙 **Avond** (Evening: 18:00-24:00)
- 📌 **Hele dag** (All-day events)

### Week View (`/week`)
Visual week calendar with:
- Time slot grid (morning/afternoon/evening)
- Event indicators (● for events)
- Daily event listings

### Month View (`/month`)
Calendar grid showing:
```
 Ma  Di  Wo  Do  Vr  Za  Zo
───────────────────────────
  1   2  •3   4   5   6   7
  8  •9  10  11 *12  13  14
 15  16  17  18  19  20  21
```
- `•` = 1-2 events on that day
- `*` = 3+ events on that day

### Year View (`/year`)
Year overview with:
- Monthly event counts
- Bar chart visualization
- Busiest month statistics

## Recurrence Options

| Pattern | Description |
|---------|-------------|
| `daily` | Every day |
| `weekly` | Every week |
| `monthly` | Every month |
| `yearly` | Every year |
| `2w` | Every 2 weeks |
| `3d` | Every 3 days |
| `weekly@ma,wo,vr` | Weekly on Monday, Wednesday, Friday |

**Day abbreviations (Dutch):** ma, di, wo, do, vr, za, zo

## REST API

When `API_ENABLED=true`, the bot exposes HTTP endpoints on port 8080.

### Authentication

Include header: `X-API-Token: your_api_token`

### Endpoints

#### Health Check
```
GET /api/health
```

#### Events

```
# List events
GET /api/events?owner_id=123&days=30

# Create event
POST /api/events?owner_id=123
Content-Type: application/json
{
  "title": "Meeting",
  "start_time": "2026-02-15T14:00:00",
  "duration_minutes": 60,
  "timezone": "Europe/Amsterdam"
}

# Get event
GET /api/events/{event_id}?owner_id=123

# Update event
PATCH /api/events/{event_id}?owner_id=123
{
  "title": "Updated Title"
}

# Delete event
DELETE /api/events/{event_id}?owner_id=123
```

#### iCal Sources

```
# List sources
GET /api/ical/sources?owner_id=123

# Add source
POST /api/ical/sources?owner_id=123
{
  "url": "https://calendar.google.com/...",
  "name": "Google Calendar"
}

# Sync source
POST /api/ical/sources/{source_id}/sync?owner_id=123

# Delete source
DELETE /api/ical/sources/{source_id}?owner_id=123
```

#### Webhooks (for n8n)

```
POST /api/webhook
X-Webhook-Secret: your_webhook_secret
Content-Type: application/json
{
  "event_type": "create",
  "data": {
    "owner_id": "123",
    "title": "Automated Event",
    "start_time": "2026-02-15T10:00:00",
    "timezone": "Europe/Amsterdam"
  }
}
```

**Supported event types:** `create`, `notify`, `sync`

## Project Structure

```
calendar/
├── src/
│   ├── main.py              # Application entry point
│   ├── api/                  # REST API (FastAPI)
│   │   └── __init__.py
│   ├── core/                 # Business logic
│   │   ├── calendar_service.py
│   │   ├── recurrence.py
│   │   └── timezone_utils.py
│   ├── database/             # SQLAlchemy models
│   │   ├── connection.py
│   │   └── models.py
│   ├── discord/              # Discord bot
│   │   ├── bot.py
│   │   └── ui_components.py
│   └── ical/                 # iCal handling
│       ├── fetcher.py
│       └── source_service.py
├── config/
│   └── settings.py           # Configuration
├── migrations/               # Alembic migrations
├── tests/                    # Unit tests
├── Dockerfile
├── requirements.txt
└── .env
```

## Database Schema

### Tables

- **calendars** - User calendars
- **events** - Calendar events
- **ical_sources** - iCal subscriptions
- **reminders** - Event reminders

### Key Fields (events)

| Field | Type | Description |
|-------|------|-------------|
| id | UUID | Primary key |
| title | VARCHAR(500) | Event title |
| start_time | TIMESTAMP | Start time (naive UTC) |
| end_time | TIMESTAMP | End time (naive UTC) |
| timezone | VARCHAR(64) | Original timezone |
| rrule | TEXT | RFC 5545 recurrence rule |
| source | VARCHAR(20) | 'internal' or 'ical' |

## Timezone Handling

All datetimes are stored in the database as **naive UTC** (without timezone info). This ensures consistent storage and comparison.

**Flow:**
```
User Input (local time) 
    → parse_datetime() → Aware datetime
    → to_utc_naive() → Naive UTC → Database

Database (naive UTC)
    → from_utc() → Aware datetime (local)
    → Display to user
```

## Docker Deployment

### docker-compose.yml

```yaml
version: '3.8'

services:
  bot:
    build: .
    env_file: .env
    ports:
      - "8080:8080"
    depends_on:
      - db
    restart: unless-stopped

  db:
    image: postgres:15
    environment:
      POSTGRES_USER: calendar
      POSTGRES_PASSWORD: calendar
      POSTGRES_DB: calendar_db
    volumes:
      - pgdata:/var/lib/postgresql/data
    restart: unless-stopped

volumes:
  pgdata:
```

### Run

```bash
docker-compose up -d
```

## n8n Integration Examples

### Create Event from n8n

```json
{
  "method": "POST",
  "url": "http://bot:8080/api/events?owner_id={{$json.discord_user_id}}",
  "headers": {
    "X-API-Token": "your_api_token",
    "Content-Type": "application/json"
  },
  "body": {
    "title": "{{$json.event_title}}",
    "start_time": "{{$json.start_time}}",
    "duration_minutes": 60
  }
}
```

### Webhook Trigger

Configure n8n to receive calendar events:

1. Set `N8N_WEBHOOK_URL` in bot's `.env`
2. Create Webhook node in n8n
3. Bot will POST to webhook on event changes

## Troubleshooting

### Common Issues

**Bot not responding to commands:**
- Ensure bot has `applications.commands` scope
- Run `/help` to verify slash commands are synced
- Check `ALLOWED_CHANNEL_IDS` if set

**iCal sync failing:**
- Verify URL is accessible (test in browser)
- Check for authentication requirements
- Review logs for specific errors

**Timezone issues:**
- Ensure `DEFAULT_TIMEZONE` is a valid IANA timezone
- All times are stored as UTC internally

**Database connection errors:**
- Verify PostgreSQL is running
- Check `DATABASE_URL` format
- Ensure database exists

### Logs

```bash
# View logs
docker logs -f calendar-bot

# Or if running directly
python -m src.main 2>&1 | tee bot.log
```

## Development

### Run Tests

```bash
pytest tests/ -v
```

### Code Style

The project uses:
- Type hints throughout
- Async/await for all I/O operations
- SQLAlchemy 2.0 style with mapped columns
- Pydantic for configuration validation

## License

MIT License

## Support

For issues and feature requests, please create an issue on the repository.
