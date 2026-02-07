"""
Prometheus Metrics for Calendar Bot.
Exposes metrics for monitoring bot health and performance.
"""

import time
from functools import wraps
from typing import Callable, Optional
import logging

try:
    from prometheus_client import (
        Counter, Histogram, Gauge, Info,
        generate_latest, CONTENT_TYPE_LATEST,
        CollectorRegistry, multiprocess, REGISTRY
    )
    PROMETHEUS_AVAILABLE = True
except ImportError:
    PROMETHEUS_AVAILABLE = False

logger = logging.getLogger(__name__)


# =============================================================================
# METRICS DEFINITIONS
# =============================================================================

if PROMETHEUS_AVAILABLE:
    # Bot info
    BOT_INFO = Info(
        "calendar_bot",
        "Calendar bot information"
    )

    # Command metrics
    COMMANDS_TOTAL = Counter(
        "calendar_commands_total",
        "Total number of commands executed",
        ["command", "status"]
    )

    COMMAND_DURATION = Histogram(
        "calendar_command_duration_seconds",
        "Command execution time in seconds",
        ["command"],
        buckets=(0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0)
    )

    # Event metrics
    EVENTS_TOTAL = Counter(
        "calendar_events_total",
        "Total number of events",
        ["action"]  # created, updated, deleted
    )

    EVENTS_ACTIVE = Gauge(
        "calendar_events_active",
        "Number of active events"
    )

    # User metrics
    USERS_ACTIVE = Gauge(
        "calendar_users_active",
        "Number of active users"
    )

    # Reminder metrics
    REMINDERS_SENT = Counter(
        "calendar_reminders_sent_total",
        "Total number of reminders sent",
        ["status"]  # success, failed
    )

    REMINDERS_PENDING = Gauge(
        "calendar_reminders_pending",
        "Number of pending reminders"
    )

    # iCal sync metrics
    ICAL_SYNCS = Counter(
        "calendar_ical_syncs_total",
        "Total number of iCal syncs",
        ["status"]  # success, failed
    )

    ICAL_SYNC_DURATION = Histogram(
        "calendar_ical_sync_duration_seconds",
        "iCal sync duration in seconds",
        buckets=(1.0, 5.0, 10.0, 30.0, 60.0)
    )

    # API metrics
    API_REQUESTS = Counter(
        "calendar_api_requests_total",
        "Total API requests",
        ["method", "endpoint", "status"]
    )

    API_REQUEST_DURATION = Histogram(
        "calendar_api_request_duration_seconds",
        "API request duration in seconds",
        ["method", "endpoint"],
        buckets=(0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5)
    )

    # Database metrics
    DB_QUERIES = Counter(
        "calendar_db_queries_total",
        "Total database queries",
        ["operation"]  # select, insert, update, delete
    )

    DB_QUERY_DURATION = Histogram(
        "calendar_db_query_duration_seconds",
        "Database query duration in seconds",
        ["operation"],
        buckets=(0.001, 0.005, 0.01, 0.05, 0.1, 0.5, 1.0)
    )

    DB_POOL_SIZE = Gauge(
        "calendar_db_pool_size",
        "Database connection pool size"
    )

    DB_POOL_CHECKED_OUT = Gauge(
        "calendar_db_pool_checked_out",
        "Database connections currently checked out"
    )

    # Error metrics
    ERRORS_TOTAL = Counter(
        "calendar_errors_total",
        "Total number of errors",
        ["type", "location"]
    )


# =============================================================================
# DECORATORS
# =============================================================================

def track_command(command_name: str):
    """Decorator to track command execution metrics."""
    def decorator(func: Callable):
        @wraps(func)
        async def wrapper(*args, **kwargs):
            if not PROMETHEUS_AVAILABLE:
                return await func(*args, **kwargs)

            start_time = time.time()
            status = "success"

            try:
                result = await func(*args, **kwargs)
                return result
            except Exception as e:
                status = "error"
                ERRORS_TOTAL.labels(type=type(e).__name__, location=command_name).inc()
                raise
            finally:
                duration = time.time() - start_time
                COMMANDS_TOTAL.labels(command=command_name, status=status).inc()
                COMMAND_DURATION.labels(command=command_name).observe(duration)

        return wrapper
    return decorator


def track_api_request(method: str, endpoint: str):
    """Decorator to track API request metrics."""
    def decorator(func: Callable):
        @wraps(func)
        async def wrapper(*args, **kwargs):
            if not PROMETHEUS_AVAILABLE:
                return await func(*args, **kwargs)

            start_time = time.time()
            status = "200"

            try:
                result = await func(*args, **kwargs)
                return result
            except Exception as e:
                status = "500"
                raise
            finally:
                duration = time.time() - start_time
                API_REQUESTS.labels(method=method, endpoint=endpoint, status=status).inc()
                API_REQUEST_DURATION.labels(method=method, endpoint=endpoint).observe(duration)

        return wrapper
    return decorator


def track_db_query(operation: str):
    """Decorator to track database query metrics."""
    def decorator(func: Callable):
        @wraps(func)
        async def wrapper(*args, **kwargs):
            if not PROMETHEUS_AVAILABLE:
                return await func(*args, **kwargs)

            start_time = time.time()

            try:
                result = await func(*args, **kwargs)
                return result
            finally:
                duration = time.time() - start_time
                DB_QUERIES.labels(operation=operation).inc()
                DB_QUERY_DURATION.labels(operation=operation).observe(duration)

        return wrapper
    return decorator


# =============================================================================
# HELPER FUNCTIONS
# =============================================================================

def set_bot_info(version: str, discord_guilds: int = 0):
    """Set bot info metrics."""
    if PROMETHEUS_AVAILABLE:
        BOT_INFO.info({
            "version": version,
            "guilds": str(discord_guilds)
        })


def record_event_action(action: str):
    """Record an event action (created/updated/deleted)."""
    if PROMETHEUS_AVAILABLE:
        EVENTS_TOTAL.labels(action=action).inc()


def update_event_count(count: int):
    """Update the active events gauge."""
    if PROMETHEUS_AVAILABLE:
        EVENTS_ACTIVE.set(count)


def update_user_count(count: int):
    """Update the active users gauge."""
    if PROMETHEUS_AVAILABLE:
        USERS_ACTIVE.set(count)


def record_reminder_sent(success: bool = True):
    """Record a reminder sent."""
    if PROMETHEUS_AVAILABLE:
        status = "success" if success else "failed"
        REMINDERS_SENT.labels(status=status).inc()


def update_pending_reminders(count: int):
    """Update pending reminders gauge."""
    if PROMETHEUS_AVAILABLE:
        REMINDERS_PENDING.set(count)


def record_ical_sync(success: bool, duration: float):
    """Record an iCal sync operation."""
    if PROMETHEUS_AVAILABLE:
        status = "success" if success else "failed"
        ICAL_SYNCS.labels(status=status).inc()
        ICAL_SYNC_DURATION.observe(duration)


def record_error(error_type: str, location: str):
    """Record an error."""
    if PROMETHEUS_AVAILABLE:
        ERRORS_TOTAL.labels(type=error_type, location=location).inc()


def update_db_pool_stats(pool_size: int, checked_out: int):
    """Update database pool statistics."""
    if PROMETHEUS_AVAILABLE:
        DB_POOL_SIZE.set(pool_size)
        DB_POOL_CHECKED_OUT.set(checked_out)


def get_metrics() -> bytes:
    """Get Prometheus metrics in exposition format."""
    if PROMETHEUS_AVAILABLE:
        return generate_latest(REGISTRY)
    return b"# Prometheus client not available\n"


def get_metrics_content_type() -> str:
    """Get the content type for Prometheus metrics."""
    if PROMETHEUS_AVAILABLE:
        return CONTENT_TYPE_LATEST
    return "text/plain"


# =============================================================================
# CONTEXT MANAGER FOR TIMING
# =============================================================================

class Timer:
    """Context manager for timing operations."""

    def __init__(self, histogram: Optional[Histogram] = None, labels: Optional[dict] = None):
        self.histogram = histogram
        self.labels = labels or {}
        self.start_time = None
        self.duration = None

    def __enter__(self):
        self.start_time = time.time()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.duration = time.time() - self.start_time
        if PROMETHEUS_AVAILABLE and self.histogram:
            self.histogram.labels(**self.labels).observe(self.duration)
        return False
