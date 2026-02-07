from sqlalchemy import Column, Integer, String, DateTime, Text, ForeignKey
from sqlalchemy.orm import declarative_base
from datetime import datetime, timezone

Base = declarative_base()

def _now_utc_naive():
    """Get current UTC time as naive datetime for database storage."""
    return datetime.now(timezone.utc).replace(tzinfo=None)

class Event(Base):
    __tablename__ = "events"

    id = Column(Integer, primary_key=True)
    title = Column(String(255), nullable=False)
    starts_at = Column(DateTime(timezone=False), nullable=False)
    duration_min = Column(Integer, nullable=False)
    notes = Column(Text)
    source = Column(String(32), default="manual")  # manual / ical
    source_id = Column(Integer, nullable=True)
    created_at = Column(DateTime(timezone=False), default=_now_utc_naive)


class ICalSource(Base):
    __tablename__ = "ical_sources"

    id = Column(Integer, primary_key=True)
    name = Column(String(255), nullable=False)
    url = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=False), default=_now_utc_naive)
