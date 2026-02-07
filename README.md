# Calendar Bot v2.0 - Enhanced

A Discord calendar bot with slash commands, rich embeds, interactive buttons, and comprehensive infrastructure.

## Features

### Discord Commands
- **Slash Commands** - Modern Discord interface with autocomplete
- **Rich Embeds** - Beautiful event displays with colors and icons
- **Interactive Buttons** - Confirmation dialogs, snooze options
- **Modal Forms** - Quick event creation with `/quick`
- **Natural Language** - Add events with `/nieuw meeting morgen 14:00 2u`
- **Smart Search** - Search with date awareness: `/search meetings last week`
- **Undo Support** - 60-second undo for accidental deletes

### Power Features (Phase 3)
- **Calendar Sharing** - Share calendars with other users (view/edit)
- **Event Categories** - Color-coded categories with auto-categorization
- **Conflict Detection** - `/conflicts` to find double-bookings
- **Free Slot Finder** - `/free` to find available time
- **User Preferences** - Timezone, daily digest, notifications

### Infrastructure (Phase 4)
- **Docker Compose** - One-command deployment with Postgres
- **REST API** - Full CRUD with Swagger docs at `/api/docs`
- **Prometheus Metrics** - Monitor bot health at `/metrics`
- **Structured Logging** - JSON logs with rotation
- **Health Checks** - Kubernetes/Docker-ready health endpoints

## Quick Start

### Option 1: Docker Compose (Recommended)

```bash
# 1. Clone and configure
cp .env.example .env
# Edit .env with your DISCORD_TOKEN

# 2. Start everything
docker-compose up -d

# 3. With monitoring (optional)
docker-compose --profile monitoring up -d
```

### Option 2: Local Development

```bash
# 1. Create virtualenv
python -m venv venv
source venv/bin/activate  # or venv\Scripts\activate on Windows

# 2. Install dependencies
pip install -r requirements.txt

# 3. Configure
cp .env.example .env
# Edit .env

# 4. Initialize database
python scripts/init_db.py

# 5. Run
python -m src.main
```

## Environment Variables

```bash
# Required
DISCORD_TOKEN=your_discord_bot_token

# Database
POSTGRES_USER=calendar
POSTGRES_PASSWORD=calendar_secret_change_me
POSTGRES_DB=calendar

# Optional
DEFAULT_TIMEZONE=Europe/Amsterdam
BOT_LANGUAGE=nl
API_ENABLED=true
API_KEY=your_api_key
LOG_LEVEL=INFO
LOG_FORMAT=json
```

See `.env.example` for all options.

## Discord Commands

### Adding Events
| Command | Description |
|---------|-------------|
| `/nieuw <text>` | Natural language: "meeting morgen 14:00 2u" |
| `/add` | Add with parameters |
| `/quick` | Modal form |

### Viewing Events
| Command | Description |
|---------|-------------|
| `/today` `/vandaag` | Today's events |
| `/tomorrow` `/morgen` | Tomorrow's events |
| `/week` | Week overview |
| `/month` `/maand` | Month calendar view |
| `/search <query>` | Smart search with dates |

### Managing Events
| Command | Description |
|---------|-------------|
| `/edit <id>` | Edit event |
| `/del <id>` | Delete with undo |
| `/conflicts [date]` | Find double bookings |
| `/free [date] [duration]` | Find free time slots |

### Sharing & Categories
| Command | Description |
|---------|-------------|
| `/share add @user` | Share calendar |
| `/share list` | Who has access |
| `/category list` | View categories |
| `/category add <name>` | Create category |

### Settings
| Command | Description |
|---------|-------------|
| `/prefs show` | View settings |
| `/prefs digest on/off` | Daily summary DM |
| `/prefs timezone <tz>` | Set timezone |

## API Endpoints

### Health & Monitoring
- `GET /health` - Health check (Docker/K8s)
- `GET /metrics` - Prometheus metrics
- `GET /api/stats` - Bot statistics

### Events
- `GET /api/events?owner_id=...` - List events
- `POST /api/events?owner_id=...` - Create event
- `GET /api/events/{id}` - Get event
- `PUT /api/events/{id}` - Update event
- `DELETE /api/events/{id}` - Delete event

### iCal
- `GET /api/ical/sources` - List sources
- `POST /api/ical/sources` - Add source
- `POST /api/ical/sources/{id}/sync` - Trigger sync

### Webhooks (n8n)
- `POST /api/webhooks/n8n` - Receive n8n events

**API Documentation:** Visit `/api/docs` for interactive Swagger UI.

## Monitoring

### Prometheus Metrics

Available at `/metrics`:
- `calendar_commands_total` - Commands executed
- `calendar_events_total` - Events created/updated/deleted
- `calendar_reminders_sent_total` - Reminders sent
- `calendar_api_requests_total` - API requests
- `calendar_errors_total` - Errors by type

### Grafana Dashboard

```bash
# Start with monitoring profile
docker-compose --profile monitoring up -d

# Access Grafana at http://localhost:3000
# Default: admin/admin
```

### Health Check

```bash
curl http://localhost:8080/health
# {"status":"healthy","database":"healthy","bot":"connected"...}
```

## File Structure

```
calendar/
├── config/
│   └── settings.py           # Configuration
├── src/
│   ├── api/
│   │   └── __init__.py       # REST API (FastAPI)
│   ├── core/
│   │   ├── calendar_service.py
│   │   ├── sharing_service.py
│   │   ├── logging_config.py # Structured logging
│   │   ├── metrics.py        # Prometheus metrics
│   │   ├── recurrence.py
│   │   └── timezone_utils.py
│   ├── database/
│   │   ├── connection.py
│   │   └── models.py
│   ├── discord/
│   │   ├── bot.py            # Slash commands
│   │   └── ui_components.py  # Embeds, buttons, modals
│   ├── ical/
│   │   ├── fetcher.py
│   │   └── source_service.py
│   └── main.py
├── migrations/
│   └── versions/             # Alembic migrations
├── monitoring/
│   ├── prometheus.yml
│   └── grafana/
├── docker-compose.yml
├── Dockerfile
├── .env.example
└── requirements.txt
```

## Database Migrations

```bash
# Generate migration
alembic revision --autogenerate -m "description"

# Apply migrations
alembic upgrade head

# Rollback
alembic downgrade -1
```

## n8n Integration

### Example: Google Calendar Sync

1. Schedule Trigger (every 15 min)
2. Google Calendar - Get events
3. HTTP Request to `/api/events` with external_id
4. Deduplicate and create

### Send Discord Notification

```json
POST /api/webhooks/n8n
{
  "event_type": "notify",
  "data": {
    "channel_id": "123456789",
    "message": "Hello from n8n!"
  }
}
```

## Changelog

### v2.0 (Current)
- ✅ Natural language event input
- ✅ Smart search with date awareness
- ✅ 60-second undo for deletes
- ✅ Calendar sharing (view/edit permissions)
- ✅ Event categories with colors
- ✅ Conflict detection
- ✅ Free slot finder
- ✅ User preferences (timezone, digest)
- ✅ Docker Compose with Postgres
- ✅ Prometheus metrics
- ✅ Structured JSON logging
- ✅ Health check endpoints

### v1.0
- Slash commands
- Rich embeds
- Interactive buttons
- iCal sync
- REST API

## Support

- API Docs: `http://localhost:8080/api/docs`
- Health: `http://localhost:8080/health`
- Metrics: `http://localhost:8080/metrics`
