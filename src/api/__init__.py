"""
REST API for Calendar Bot - Enhanced with n8n Integration
Provides HTTP endpoints for external integrations and automation.

Note: All datetimes from the database are naive UTC.
"""

import logging
import time
from datetime import datetime, timedelta
from typing import Optional, List, Any

from fastapi import FastAPI, Depends, HTTPException, Header, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import BaseModel, Field
import httpx

from config import settings
from src.database import get_db_session, AsyncSession
from src.core import CalendarService, now_utc_naive

logger = logging.getLogger(__name__)


# =============================================================================
# PYDANTIC MODELS
# =============================================================================

class EventCreate(BaseModel):
    """Schema for creating a new event."""
    title: str = Field(..., min_length=1, max_length=500)
    start_time: datetime
    end_time: Optional[datetime] = None
    duration_minutes: Optional[int] = Field(default=60, ge=1, le=1440)
    description: Optional[str] = None
    location: Optional[str] = None
    all_day: bool = False
    timezone: str = Field(default="Europe/Amsterdam")
    rrule: Optional[str] = None
    tags: List[str] = Field(default_factory=list)
    color: Optional[str] = None
    source: str = Field(default="api")
    external_id: Optional[str] = None
    external_source: Optional[str] = None


class EventUpdate(BaseModel):
    """Schema for updating an existing event."""
    title: Optional[str] = None
    start_time: Optional[datetime] = None
    end_time: Optional[datetime] = None
    description: Optional[str] = None
    location: Optional[str] = None
    all_day: Optional[bool] = None
    timezone: Optional[str] = None
    rrule: Optional[str] = None
    tags: Optional[List[str]] = None
    color: Optional[str] = None


class EventResponse(BaseModel):
    """Schema for event responses."""
    id: str
    title: str
    start_time: datetime
    end_time: datetime
    description: Optional[str]
    location: Optional[str]
    all_day: bool
    timezone: str
    rrule: Optional[str]
    tags: List[str]
    color: Optional[str]
    source: str
    created_at: datetime
    updated_at: Optional[datetime] = None
    external_id: Optional[str] = None


class EventListResponse(BaseModel):
    """Schema for paginated event list responses."""
    events: List[EventResponse]
    total: int
    limit: int
    offset: int
    has_more: bool


class ICalSourceCreate(BaseModel):
    """Schema for creating an iCal source subscription."""
    url: str
    name: str = "iCal Import"
    sync_interval: int = 30


class ICalSourceResponse(BaseModel):
    """Schema for iCal source responses."""
    id: str
    name: str
    url: str
    enabled: bool
    sync_interval: int
    last_sync: Optional[datetime]
    last_sync_status: Optional[str] = None
    events_count: int


class WebhookPayload(BaseModel):
    """Schema for incoming webhook payloads from n8n."""
    event_type: str
    data: dict
    source: str = "n8n"
    timestamp: datetime = Field(default_factory=now_utc_naive)


class NotifyPayload(BaseModel):
    """Schema for notification requests."""
    user_id: Optional[str] = None
    channel_id: Optional[str] = None
    message: str
    embed_title: Optional[str] = None
    embed_description: Optional[str] = None
    embed_color: Optional[int] = None


class HealthResponse(BaseModel):
    """Schema for health check responses."""
    status: str
    timestamp: str
    version: str
    uptime_seconds: float
    database: str
    bot: str


# =============================================================================
# FASTAPI APP
# =============================================================================

# Track startup time for uptime calculation
_startup_time = time.time()

app = FastAPI(
    title="Calendar Bot API",
    description="REST API for Discord Calendar Bot with n8n integration",
    version="2.0.0",
    docs_url="/api/docs",
    redoc_url="/api/redoc",
)

# Security: Configure CORS properly
# In production, set ALLOWED_ORIGINS environment variable
import os
allowed_origins = os.environ.get("ALLOWED_ORIGINS", "http://localhost:8080,http://127.0.0.1:8080").split(",")

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Requested-With"],
    max_age=600,  # Cache preflight for 10 minutes
)


# Security Headers Middleware
from starlette.middleware.base import BaseHTTPMiddleware

class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        # Prevent clickjacking
        response.headers["X-Frame-Options"] = "DENY"
        # Prevent MIME type sniffing
        response.headers["X-Content-Type-Options"] = "nosniff"
        # Enable XSS filter
        response.headers["X-XSS-Protection"] = "1; mode=block"
        # Referrer policy
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        # Permissions policy
        response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
        # Content Security Policy (adjust as needed)
        if not request.url.path.startswith("/api/docs") and not request.url.path.startswith("/api/redoc"):
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; "
                "script-src 'self' 'unsafe-inline'; "
                "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
                "img-src 'self' data: https:; "
                "font-src 'self' https://fonts.gstatic.com; "
                "connect-src 'self' ws: wss:; "
                "frame-ancestors 'none';"
            )
        return response

app.add_middleware(SecurityHeadersMiddleware)

# Setup Web UI
try:
    from src.web import setup_web_ui
    setup_web_ui(app)
    logger.info("Web UI enabled at /")
except ImportError as e:
    logger.warning(f"Web UI not available: {e}")

# Setup Auth Routes
try:
    from src.core.auth_routes import router as auth_router
    app.include_router(auth_router)
    logger.info("Auth routes enabled at /api/auth")
except ImportError as e:
    logger.warning(f"Auth routes not available: {e}")

# Setup WebSocket Routes
try:
    from src.core.websocket import ws_router
    app.include_router(ws_router)
    logger.info("WebSocket routes enabled at /ws")
except ImportError as e:
    logger.warning(f"WebSocket routes not available: {e}")

# Setup Analytics Routes
try:
    from src.core.analytics import AnalyticsService
    import re
    
    def validate_owner_id(owner_id: str) -> str:
        """Validate owner_id format to prevent injection."""
        if not re.match(r'^[a-zA-Z0-9_-]{1,64}$', owner_id):
            raise HTTPException(status_code=400, detail="Invalid owner_id format")
        return owner_id
    
    @app.get("/api/analytics/summary", tags=["Analytics"])
    async def get_analytics_summary(
        owner_id: str = Query(..., min_length=1, max_length=64),
        session: AsyncSession = Depends(get_db_session),
    ):
        """Get complete analytics summary."""
        owner_id = validate_owner_id(owner_id)
        service = AnalyticsService(session)
        return await service.get_summary(owner_id)
    
    @app.get("/api/analytics/heatmap", tags=["Analytics"])
    async def get_analytics_heatmap(
        owner_id: str = Query(..., min_length=1, max_length=64),
        weeks: int = Query(12, ge=1, le=52),
        session: AsyncSession = Depends(get_db_session),
    ):
        """Get activity heatmap data."""
        owner_id = validate_owner_id(owner_id)
        service = AnalyticsService(session)
        return {"heatmap": await service.get_heatmap_data(owner_id, weeks)}
    
    logger.info("Analytics routes enabled at /api/analytics")
except ImportError as e:
    logger.warning(f"Analytics routes not available: {e}")


# =============================================================================
# REQUEST TRACKING MIDDLEWARE
# =============================================================================

@app.middleware("http")
async def track_requests(request: Request, call_next):
    """Track request metrics."""
    start_time = time.time()

    response = await call_next(request)

    duration = time.time() - start_time

    # Log request
    logger.info(
        f"{request.method} {request.url.path} - {response.status_code} ({duration:.3f}s)"
    )

    # Track metrics if available
    try:
        from src.core.metrics import API_REQUESTS, API_REQUEST_DURATION, PROMETHEUS_AVAILABLE
        if PROMETHEUS_AVAILABLE:
            endpoint = request.url.path
            API_REQUESTS.labels(
                method=request.method,
                endpoint=endpoint,
                status=str(response.status_code)
            ).inc()
            API_REQUEST_DURATION.labels(
                method=request.method,
                endpoint=endpoint
            ).observe(duration)
    except ImportError:
        pass

    return response


# =============================================================================
# AUTHENTICATION
# =============================================================================

async def verify_api_token(
    authorization: Optional[str] = Header(None),
    x_api_token: Optional[str] = Header(None, alias="X-API-Token")
) -> str:
    if not settings.api_token:
        return "anonymous"

    token = x_api_token
    if not token and authorization:
        if authorization.startswith("Bearer "):
            token = authorization[7:]
        else:
            token = authorization

    if not token:
        raise HTTPException(status_code=401, detail="API token required")

    import secrets as _secrets
    if not _secrets.compare_digest(token, settings.api_token):
        raise HTTPException(status_code=401, detail="Invalid API token")

    return token


async def verify_webhook_secret(
    x_webhook_secret: str = Header(..., alias="X-Webhook-Secret")
) -> str:
    if not settings.api_webhook_secret:
        return "ok"

    import secrets as _secrets
    if not _secrets.compare_digest(x_webhook_secret, settings.api_webhook_secret):
        raise HTTPException(401, "Invalid webhook secret")

    return x_webhook_secret


# =============================================================================
# HEALTH & METRICS
# =============================================================================

@app.get("/health", tags=["Health"])
@app.get("/api/health", tags=["Health"])
async def health_check():
    """Health check endpoint for Docker/Kubernetes."""
    uptime = time.time() - _startup_time

    # Check database
    db_status = "healthy"
    try:
        from sqlalchemy import text
        from src.database import get_session
        async with get_session() as session:
            await session.execute(text("SELECT 1"))
    except Exception as e:
        db_status = f"unhealthy: {str(e)}"

    # Check bot
    bot_status = "unknown"
    try:
        from src.discord import bot
        if bot.is_ready():
            bot_status = "connected"
        elif bot.is_closed():
            bot_status = "disconnected"
        else:
            bot_status = "connecting"
    except Exception:
        bot_status = "not_initialized"

    status = "healthy" if db_status == "healthy" else "degraded"

    return HealthResponse(
        status=status,
        timestamp=now_utc_naive().isoformat() + "Z",
        version="2.0.0",
        uptime_seconds=round(uptime, 2),
        database=db_status,
        bot=bot_status
    )


@app.get("/metrics", tags=["Monitoring"])
@app.get("/api/metrics", tags=["Monitoring"])
async def get_metrics():
    """Prometheus metrics endpoint."""
    try:
        from src.core.metrics import get_metrics, get_metrics_content_type
        return Response(
            content=get_metrics(),
            media_type=get_metrics_content_type()
        )
    except ImportError:
        return PlainTextResponse(
            "# Prometheus client not installed\n",
            media_type="text/plain"
        )


@app.get("/api/stats", tags=["Monitoring"])
async def get_stats(
    session: AsyncSession = Depends(get_db_session),
    _: str = Depends(verify_api_token)
):
    """Get bot statistics."""
    from sqlalchemy import select, func
    from src.database.models import Event, Calendar, Reminder

    # Count events
    event_count = await session.scalar(select(func.count(Event.id)))

    # Count calendars
    calendar_count = await session.scalar(select(func.count(Calendar.id)))

    # Count pending reminders
    reminder_count = await session.scalar(
        select(func.count(Reminder.id)).where(Reminder.sent == False)
    )

    # Get bot info
    guilds = 0
    users = 0
    try:
        from src.discord import bot
        if bot.is_ready():
            guilds = len(bot.guilds)
            users = sum(g.member_count or 0 for g in bot.guilds)
    except Exception:
        pass

    return {
        "events": event_count,
        "calendars": calendar_count,
        "pending_reminders": reminder_count,
        "discord_guilds": guilds,
        "discord_users": users,
        "uptime_seconds": round(time.time() - _startup_time, 2)
    }


# =============================================================================
# EVENTS
# =============================================================================

@app.get("/api/events", response_model=EventListResponse, tags=["Events"])
async def list_events(
    owner_id: str = Query(...),
    start: Optional[datetime] = Query(None),
    end: Optional[datetime] = Query(None),
    days: int = Query(default=30, ge=1, le=365),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    tags: Optional[str] = Query(None),
    session: AsyncSession = Depends(get_db_session),
    _: str = Depends(verify_api_token)
):
    service = CalendarService(session)

    if not start:
        start = now_utc_naive()
    if not end:
        end = start + timedelta(days=days)

    events = await service.get_events_in_range(
        owner_id, start, end,
        timezone=settings.default_timezone,
        include_recurring=True
    )

    if tags:
        tag_list = [t.strip().lower() for t in tags.split(",")]
        events = [e for e in events if any(t.lower() in (e.tags or []) for t in tag_list)]

    total = len(events)
    events = events[offset:offset + limit]

    return EventListResponse(
        events=[_event_to_response(e) for e in events],
        total=total,
        limit=limit,
        offset=offset,
        has_more=offset + len(events) < total
    )


@app.post("/api/events", response_model=EventResponse, status_code=201, tags=["Events"])
async def create_event(
    event: EventCreate,
    owner_id: str = Query(...),
    session: AsyncSession = Depends(get_db_session),
    _: str = Depends(verify_api_token)
):
    service = CalendarService(session)

    end_time = event.end_time or (event.start_time + timedelta(minutes=event.duration_minutes))

    metadata = {}
    if event.external_id:
        metadata["external_id"] = event.external_id
    if event.external_source:
        metadata["external_source"] = event.external_source

    new_event = await service.create_event(
        owner_id=owner_id,
        title=event.title,
        start_time=event.start_time,
        end_time=end_time,
        timezone=event.timezone,
        description=event.description,
        location=event.location,
        all_day=event.all_day,
        rrule=event.rrule,
        tags=event.tags,
        color=event.color,
        metadata=metadata,
    )

    await session.commit()
    await _trigger_n8n_webhook("event.created", _event_to_dict(new_event))

    return _event_to_response(new_event)


@app.get("/api/events/{event_id}", response_model=EventResponse, tags=["Events"])
async def get_event(
    event_id: str,
    session: AsyncSession = Depends(get_db_session),
    _: str = Depends(verify_api_token)
):
    service = CalendarService(session)
    event = await service.get_event(event_id)

    if not event:
        raise HTTPException(status_code=404, detail="Event not found")

    return _event_to_response(event)


@app.get("/api/events/by-external-id/{external_id}", response_model=EventResponse, tags=["Events"])
async def get_event_by_external_id(
    external_id: str,
    owner_id: str = Query(...),
    session: AsyncSession = Depends(get_db_session),
    _: str = Depends(verify_api_token)
):
    from sqlalchemy import select
    from src.database.models import Event, Calendar

    result = await session.execute(
        select(Event)
        .join(Calendar)
        .where(
            Calendar.owner_id == owner_id,
            Event.meta["external_id"].astext == external_id
        )
    )
    event = result.scalar_one_or_none()

    if not event:
        raise HTTPException(status_code=404, detail="Event not found")

    return _event_to_response(event)


@app.put("/api/events/{event_id}", response_model=EventResponse, tags=["Events"])
async def update_event(
    event_id: str,
    updates: EventUpdate,
    owner_id: str = Query(...),
    session: AsyncSession = Depends(get_db_session),
    _: str = Depends(verify_api_token)
):
    service = CalendarService(session)

    update_dict = updates.model_dump(exclude_unset=True)
    event = await service.update_event(event_id, owner_id, **update_dict)

    if not event:
        raise HTTPException(status_code=404, detail="Event not found")

    await session.commit()
    await _trigger_n8n_webhook("event.updated", _event_to_dict(event))

    return _event_to_response(event)


@app.delete("/api/events/{event_id}", tags=["Events"])
async def delete_event(
    event_id: str,
    owner_id: str = Query(...),
    delete_series: bool = Query(False),
    session: AsyncSession = Depends(get_db_session),
    _: str = Depends(verify_api_token)
):
    service = CalendarService(session)

    event = await service.get_event(event_id)
    event_info = _event_to_dict(event) if event else {"id": event_id}

    deleted = await service.delete_event(event_id, owner_id, delete_series)

    if not deleted:
        raise HTTPException(status_code=404, detail="Event not found")

    await session.commit()
    await _trigger_n8n_webhook("event.deleted", event_info)

    return {"success": True, "deleted": event_id}


# =============================================================================
# N8N WEBHOOK
# =============================================================================

@app.post("/api/webhooks/n8n", tags=["Webhooks"])
async def n8n_webhook(
    payload: WebhookPayload,
    session: AsyncSession = Depends(get_db_session),
    _: str = Depends(verify_webhook_secret)
):
    event_type = payload.event_type.lower()
    data = payload.data

    logger.info(f"Received n8n webhook: {event_type}")

    if event_type == "create":
        event_data = EventCreate(**data)
        owner_id = data.get("owner_id")
        if not owner_id:
            raise HTTPException(400, "owner_id required")

        service = CalendarService(session)
        end_time = event_data.end_time or (event_data.start_time + timedelta(minutes=event_data.duration_minutes))

        event = await service.create_event(
            owner_id=owner_id,
            title=event_data.title,
            start_time=event_data.start_time,
            end_time=end_time,
            timezone=event_data.timezone,
            description=event_data.description,
            location=event_data.location,
        )
        await session.commit()

        return {"status": "created", "event_id": event.id}

    elif event_type == "notify":
        notify_data = NotifyPayload(**data)
        await _send_discord_notification(notify_data)
        return {"status": "sent"}

    elif event_type == "sync":
        from src.ical import ICalSyncService, ICalSourceService

        owner_id = data.get("owner_id")
        source_id = data.get("source_id")

        sync_service = ICalSyncService(session)

        if source_id:
            source_srv = ICalSourceService(session)
            source = await source_srv.get_source(source_id)
            if source:
                result = await sync_service.sync_source(source)
                await session.commit()
                return {"status": "synced", "result": result}
        elif owner_id:
            result = await sync_service.sync_all_sources(owner_id)
            await session.commit()
            return {"status": "synced", "result": result}

        raise HTTPException(400, "owner_id or source_id required")

    else:
        raise HTTPException(400, f"Unknown event_type: {event_type}")


# =============================================================================
# ICAL
# =============================================================================

@app.get("/api/ical/sources", response_model=List[ICalSourceResponse], tags=["iCal"])
async def list_ical_sources(
    owner_id: str = Query(...),
    session: AsyncSession = Depends(get_db_session),
    _: str = Depends(verify_api_token)
):
    from src.ical import ICalSourceService

    service = ICalSourceService(session)
    sources = await service.get_user_sources(owner_id)

    return [
        ICalSourceResponse(
            id=s.id,
            name=s.name,
            url=s.url,
            enabled=s.enabled,
            sync_interval=s.sync_interval,
            last_sync=s.last_sync,
            last_sync_status=s.last_sync_status,
            events_count=s.events_count,
        )
        for s in sources
    ]


@app.post("/api/ical/sources", response_model=ICalSourceResponse, status_code=201, tags=["iCal"])
async def add_ical_source(
    source: ICalSourceCreate,
    owner_id: str = Query(...),
    session: AsyncSession = Depends(get_db_session),
    _: str = Depends(verify_api_token)
):
    from src.ical import ICalSourceService

    service = ICalSourceService(session)

    try:
        new_source = await service.add_source(
            owner_id=owner_id,
            url=source.url,
            name=source.name,
            sync_interval=source.sync_interval,
        )
        await session.commit()
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    return ICalSourceResponse(
        id=new_source.id,
        name=new_source.name,
        url=new_source.url,
        enabled=new_source.enabled,
        sync_interval=new_source.sync_interval,
        last_sync=new_source.last_sync,
        last_sync_status=new_source.last_sync_status,
        events_count=new_source.events_count,
    )


@app.post("/api/ical/sources/{source_id}/sync", tags=["iCal"])
async def sync_ical_source(
    source_id: str,
    owner_id: str = Query(...),
    session: AsyncSession = Depends(get_db_session),
    _: str = Depends(verify_api_token)
):
    from src.ical import ICalSourceService, ICalSyncService

    source_service = ICalSourceService(session)
    sync_service = ICalSyncService(session)

    source = await source_service.get_source(source_id)
    if not source:
        raise HTTPException(status_code=404, detail="Source not found")

    result = await sync_service.sync_source(
        source,
        lookahead_days=settings.ical_lookahead_days
    )

    await session.commit()
    return result


@app.delete("/api/ical/sources/{source_id}", tags=["iCal"])
async def delete_ical_source(
    source_id: str,
    owner_id: str = Query(...),
    session: AsyncSession = Depends(get_db_session),
    _: str = Depends(verify_api_token)
):
    from src.ical import ICalSourceService

    service = ICalSourceService(session)

    try:
        deleted = await service.delete_source(source_id, owner_id)
    except PermissionError:
        raise HTTPException(status_code=403, detail="Not authorized")

    if not deleted:
        raise HTTPException(status_code=404, detail="Source not found")

    await session.commit()
    return {"success": True, "deleted": source_id}


# =============================================================================
# HELPERS
# =============================================================================

def _event_to_response(event) -> EventResponse:
    external_id = None
    if event.meta and isinstance(event.meta, dict):
       external_id = event.meta.get("external_id")

    return EventResponse(
        id=event.id,
        title=event.title,
        start_time=event.start_time,
        end_time=event.end_time,
        description=event.description,
        location=event.location,
        all_day=event.all_day,
        timezone=event.timezone,
        rrule=event.rrule,
        tags=event.tags or [],
        color=event.color,
        source=event.source,
        created_at=event.created_at,
        updated_at=getattr(event, 'updated_at', None),
        external_id=external_id,
    )


def _event_to_dict(event) -> dict:
    if not event:
        return {}
    return {
        "id": event.id,
        "title": event.title,
        "start_time": event.start_time.isoformat() if event.start_time else None,
        "end_time": event.end_time.isoformat() if event.end_time else None,
        "description": event.description,
        "location": event.location,
        "timezone": event.timezone,
        "source": event.source,
    }


async def _trigger_n8n_webhook(event_type: str, data: dict):
    if not settings.n8n_webhook_url:
        return

    try:
        async with httpx.AsyncClient(timeout=10) as client:
            await client.post(
                settings.n8n_webhook_url,
                json={
                    "event_type": event_type,
                    "data": data,
                    "timestamp": now_utc_naive().isoformat()
                }
            )
    except Exception as e:
        logger.warning(f"Failed to trigger n8n webhook: {e}")


async def _send_discord_notification(payload: NotifyPayload):
    from src.discord import bot
    import discord

    try:
        if payload.channel_id:
            channel = bot.get_channel(int(payload.channel_id))
            if not channel:
                channel = await bot.fetch_channel(int(payload.channel_id))

            if channel:
                if payload.embed_title:
                    embed = discord.Embed(
                        title=payload.embed_title,
                        description=payload.embed_description,
                        color=payload.embed_color or 0x5865F2
                    )
                    await channel.send(content=payload.message, embed=embed)
                else:
                    await channel.send(payload.message)

        elif payload.user_id:
            user = await bot.fetch_user(int(payload.user_id))
            if user:
                await user.send(payload.message)

    except Exception as e:
        logger.error(f"Failed to send Discord notification: {e}")
        raise HTTPException(500, f"Failed to send notification: {e}")
