"""
Database models for the Calendar Application.
Uses SQLAlchemy 2.0 with async support.

Note: All datetime columns use TIMESTAMP WITHOUT TIME ZONE,
so all stored values must be naive UTC datetimes.
"""

from datetime import datetime, timezone
from typing import Optional, Any
from uuid import uuid4

from sqlalchemy import (
    String, Text, Boolean, Integer, DateTime, ForeignKey, JSON,
    Index, UniqueConstraint
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
from sqlalchemy.dialects.postgresql import UUID


def _now_utc_naive() -> datetime:
    """Get current UTC time as naive datetime (for database storage)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Base(DeclarativeBase):
    """Base class for all models."""
    pass


class Calendar(Base):
    """Calendar model - groups events together."""

    __tablename__ = "calendars"

    id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        primary_key=True,
        default=lambda: str(uuid4())
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    color: Mapped[str] = mapped_column(String(7), default="#3788d8")  # Hex color
    owner_id: Mapped[str] = mapped_column(String(64), nullable=False)  # Discord user ID
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    timezone: Mapped[str] = mapped_column(String(64), default="UTC")

    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=_now_utc_naive
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=_now_utc_naive, onupdate=_now_utc_naive
    )

    # Relationships
    events: Mapped[list["Event"]] = relationship(
        "Event", back_populates="calendar", cascade="all, delete-orphan"
    )
    ical_sources: Mapped[list["ICalSource"]] = relationship(
        "ICalSource", back_populates="calendar", cascade="all, delete-orphan"
    )

    __table_args__ = (
        Index("idx_calendar_owner", "owner_id"),
    )


class Event(Base):
    """Event model - individual calendar events."""

    __tablename__ = "events"

    id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        primary_key=True,
        default=lambda: str(uuid4())
    )
    calendar_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("calendars.id", ondelete="CASCADE"),
        nullable=False
    )

    # Core event data
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    location: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)

    # Time fields (stored in UTC)
    start_time: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    end_time: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    all_day: Mapped[bool] = mapped_column(Boolean, default=False)
    timezone: Mapped[str] = mapped_column(String(64), default="UTC")

    # Recurrence
    rrule: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # RFC 5545 RRULE
    recurrence_id: Mapped[Optional[str]] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("events.id", ondelete="SET NULL"),
        nullable=True
    )
    is_exception: Mapped[bool] = mapped_column(Boolean, default=False)
    original_start: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    # Metadata
    tags: Mapped[Optional[list]] = mapped_column(JSON, default=list)
    meta: Mapped[Optional[dict]] = mapped_column("metadata", JSON, default=dict)
    color: Mapped[Optional[str]] = mapped_column(String(7), nullable=True)
    category_id: Mapped[Optional[str]] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("categories.id", ondelete="SET NULL"),
        nullable=True
    )

    # Source tracking
    source: Mapped[str] = mapped_column(
        String(20), default="internal"
    )  # 'internal' or 'ical'
    ical_uid: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    ical_source_id: Mapped[Optional[str]] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("ical_sources.id", ondelete="SET NULL"),
        nullable=True
    )

    # Discord integration
    created_by: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)  # Discord user ID
    reminder_sent: Mapped[bool] = mapped_column(Boolean, default=False)

    # Timestamps
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=_now_utc_naive
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=_now_utc_naive, onupdate=_now_utc_naive
    )

    # Relationships
    calendar: Mapped["Calendar"] = relationship("Calendar", back_populates="events")
    ical_source: Mapped[Optional["ICalSource"]] = relationship("ICalSource", back_populates="events")

    # Self-referential for recurring event instances
    parent_event: Mapped[Optional["Event"]] = relationship(
        "Event",
        remote_side=[id],
        backref="instances"
    )

    __table_args__ = (
        Index("idx_event_calendar", "calendar_id"),
        Index("idx_event_start", "start_time"),
        Index("idx_event_end", "end_time"),
        Index("idx_event_source", "source"),
        Index("idx_event_ical_uid", "ical_uid"),
        Index("idx_event_recurrence", "recurrence_id"),
        Index("idx_event_category", "category_id"),
    )

    def to_dict(self) -> dict[str, Any]:
        """Convert event to dictionary."""
        return {
            "id": self.id,
            "calendar_id": self.calendar_id,
            "title": self.title,
            "description": self.description,
            "location": self.location,
            "start_time": self.start_time.isoformat() if self.start_time else None,
            "end_time": self.end_time.isoformat() if self.end_time else None,
            "all_day": self.all_day,
            "timezone": self.timezone,
            "rrule": self.rrule,
            "recurrence_id": self.recurrence_id,
            "is_exception": self.is_exception,
            "tags": self.tags,
            "metadata": self.meta,
            "color": self.color,
            "source": self.source,
            "created_by": self.created_by,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class ICalSource(Base):
    """iCal subscription source model."""

    __tablename__ = "ical_sources"

    id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        primary_key=True,
        default=lambda: str(uuid4())
    )
    calendar_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("calendars.id", ondelete="CASCADE"),
        nullable=False
    )

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    color: Mapped[str] = mapped_column(String(7), default="#9e9e9e")

    # Sync settings
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    sync_interval: Mapped[int] = mapped_column(Integer, default=30)  # minutes
    last_sync: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    last_sync_status: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    last_sync_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    events_count: Mapped[int] = mapped_column(Integer, default=0)

    # Metadata
    created_by: Mapped[str] = mapped_column(String(64), nullable=False)  # Discord user ID
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=_now_utc_naive
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=_now_utc_naive, onupdate=_now_utc_naive
    )

    # Relationships
    calendar: Mapped["Calendar"] = relationship("Calendar", back_populates="ical_sources")
    events: Mapped[list["Event"]] = relationship("Event", back_populates="ical_source")

    __table_args__ = (
        Index("idx_ical_source_calendar", "calendar_id"),
        Index("idx_ical_source_enabled", "enabled"),
        UniqueConstraint("calendar_id", "url", name="uq_calendar_url"),
    )

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary."""
        return {
            "id": self.id,
            "calendar_id": self.calendar_id,
            "name": self.name,
            "url": self.url,
            "color": self.color,
            "enabled": self.enabled,
            "sync_interval": self.sync_interval,
            "last_sync": self.last_sync.isoformat() if self.last_sync else None,
            "last_sync_status": self.last_sync_status,
            "events_count": self.events_count,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class Reminder(Base):
    """Reminder model for event notifications."""

    __tablename__ = "reminders"

    id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        primary_key=True,
        default=lambda: str(uuid4())
    )
    event_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("events.id", ondelete="CASCADE"),
        nullable=False
    )

    remind_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    minutes_before: Mapped[int] = mapped_column(Integer, default=15)
    sent: Mapped[bool] = mapped_column(Boolean, default=False)
    sent_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    # Target
    channel_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    user_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=_now_utc_naive
    )

    __table_args__ = (
        Index("idx_reminder_remind_at", "remind_at"),
        Index("idx_reminder_sent", "sent"),
    )


class CalendarShare(Base):
    """Calendar sharing permissions."""

    __tablename__ = "calendar_shares"

    id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        primary_key=True,
        default=lambda: str(uuid4())
    )
    calendar_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("calendars.id", ondelete="CASCADE"),
        nullable=False
    )
    user_id: Mapped[str] = mapped_column(String(64), nullable=False)  # Discord user ID

    # Permission level: 'view' or 'edit'
    permission: Mapped[str] = mapped_column(String(20), default="view")

    # Invitation tracking
    invited_by: Mapped[str] = mapped_column(String(64), nullable=False)
    accepted: Mapped[bool] = mapped_column(Boolean, default=True)  # Auto-accept for now

    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=_now_utc_naive
    )

    __table_args__ = (
        Index("idx_share_calendar", "calendar_id"),
        Index("idx_share_user", "user_id"),
        UniqueConstraint("calendar_id", "user_id", name="uq_calendar_user_share"),
    )


class Category(Base):
    """Event categories with colors and icons."""

    __tablename__ = "categories"

    id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        primary_key=True,
        default=lambda: str(uuid4())
    )
    owner_id: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    color: Mapped[str] = mapped_column(String(7), default="#3788d8")  # Hex color
    emoji: Mapped[str] = mapped_column(String(10), default="📅")

    # Auto-apply rules (JSON: {"keywords": ["meeting", "call"], "time_range": {"start": "09:00", "end": "17:00"}})
    auto_rules: Mapped[Optional[dict]] = mapped_column(JSON, default=dict)

    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=_now_utc_naive
    )

    __table_args__ = (
        Index("idx_category_owner", "owner_id"),
        UniqueConstraint("owner_id", "name", name="uq_owner_category_name"),
    )


class UserPreferences(Base):
    """User preferences and settings."""

    __tablename__ = "user_preferences"

    user_id: Mapped[str] = mapped_column(String(64), primary_key=True)

    # Timezone
    timezone: Mapped[str] = mapped_column(String(64), default="Europe/Amsterdam")

    # Digest preferences
    daily_digest_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    daily_digest_time: Mapped[str] = mapped_column(String(5), default="08:00")  # HH:MM
    weekly_digest_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    weekly_digest_day: Mapped[int] = mapped_column(Integer, default=0)  # 0=Monday

    # Default reminder settings
    default_reminder_minutes: Mapped[int] = mapped_column(Integer, default=15)

    # UI preferences
    show_weekends: Mapped[bool] = mapped_column(Boolean, default=True)
    week_starts_on: Mapped[int] = mapped_column(Integer, default=0)  # 0=Monday, 6=Sunday
    time_format: Mapped[str] = mapped_column(String(10), default="24h")  # "24h" or "12h"

    # Notification preferences
    dm_notifications: Mapped[bool] = mapped_column(Boolean, default=True)

    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=_now_utc_naive, onupdate=_now_utc_naive
    )
