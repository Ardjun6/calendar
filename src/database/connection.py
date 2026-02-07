"""
Database connection and session management.
Uses asyncpg for async PostgreSQL operations.
"""

import logging
from contextlib import asynccontextmanager
from typing import AsyncGenerator

from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import AsyncAdaptedQueuePool

from config import settings
from .models import Base

# Re-export AsyncSession for convenience
__all__ = [
    "AsyncSession",
    "get_session",
    "get_db_session",
    "init_database",
    "close_database",
    "engine",
    "async_session_factory",
]

logger = logging.getLogger(__name__)


def get_async_database_url() -> str:
    """Convert database URL to async format."""
    url = settings.database_url
    if url.startswith("postgresql://"):
        return url.replace("postgresql://", "postgresql+asyncpg://", 1)
    return url


# Create async engine with connection pooling
engine = create_async_engine(
    get_async_database_url(),
    echo=settings.log_level == "DEBUG",
    pool_size=10,
    max_overflow=20,
    pool_timeout=30,
    pool_recycle=1800,
    pool_pre_ping=True,
)

# Create async session factory
async_session_factory = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)


async def init_database() -> None:
    """Initialize database tables."""
    logger.info("Initializing database...")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    logger.info("Database initialized successfully")


async def close_database() -> None:
    """Close database connections."""
    logger.info("Closing database connections...")
    await engine.dispose()
    logger.info("Database connections closed")


@asynccontextmanager
async def get_session() -> AsyncGenerator[AsyncSession, None]:
    """Get an async database session.
    
    Note: Callers are responsible for committing.
    The session will auto-rollback on exception.
    """
    async with async_session_factory() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    """Dependency for getting database sessions (for FastAPI)."""
    async with get_session() as session:
        yield session
