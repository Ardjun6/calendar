#!/usr/bin/env python3
"""
Database initialization script.
Creates tables and runs migrations.
"""

import asyncio
import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.database import init_database, close_database


async def main():
    """Initialize the database."""
    print("Initializing database...")

    try:
        await init_database()
        print("✅ Database initialized successfully!")
    except Exception as e:
        print(f"❌ Failed to initialize database: {e}")
        raise
    finally:
        await close_database()


if __name__ == "__main__":
    asyncio.run(main())
