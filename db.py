from sqlalchemy import create_engine, Column, Integer, String, DateTime, Text, Boolean
source = Column(String(32), nullable=False, default="manual")  # manual or ical
ical_source_id = Column(Integer, nullable=True)
ical_uid = Column(String(255), nullable=True)
class ICalSource(Base):
    __tablename__ = "ical_sources"

    id = Column(Integer, primary_key=True)
    name = Column(String(255), nullable=True)
    url = Column(Text, nullable=False)
    enabled = Column(Boolean, nullable=False, default=True)
    created_by = Column(String(64), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False)
