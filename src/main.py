"""
Calendar Bot - Main Entry Point
Enhanced version with slash commands, embeds, and n8n integration.
"""

import asyncio
import logging
import os
import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from config import settings


def setup_logging():
    """Configure structured logging."""
    from src.core.logging_config import setup_logging as configure_logging

    log_file = os.environ.get("LOG_FILE", "logs/calendar.log")
    log_format = os.environ.get("LOG_FORMAT", "text")
    log_level = os.environ.get("LOG_LEVEL", settings.log_level)

    configure_logging(
        level=log_level,
        log_format=log_format,
        log_file=log_file if log_format == "json" else None,
        max_bytes=int(os.environ.get("LOG_MAX_SIZE", 10 * 1024 * 1024)),
        backup_count=int(os.environ.get("LOG_BACKUP_COUNT", 5)),
    )


def setup_metrics():
    """Initialize Prometheus metrics."""
    try:
        from src.core.metrics import set_bot_info, PROMETHEUS_AVAILABLE
        if PROMETHEUS_AVAILABLE:
            set_bot_info(version="2.0.0")
            logging.getLogger(__name__).info("Prometheus metrics initialized")
    except ImportError:
        logging.getLogger(__name__).info("Prometheus client not available, metrics disabled")


async def run_bot():
    """Run the Discord bot."""
    from src.database import init_database, close_database
    from src.discord import bot

    logger = logging.getLogger(__name__)

    # Initialize database
    try:
        await init_database()
        logger.info("Database initialized")
    except Exception as e:
        logger.error(f"Failed to initialize database: {e}")
        raise

    # Start bot
    try:
        logger.info("Starting Discord bot with slash commands...")
        await bot.start(settings.discord_token)
    except Exception as e:
        logger.error(f"Bot error: {e}")
        raise
    finally:
        await close_database()


async def run_api():
    """Run the REST API server."""
    import uvicorn
    from src.api import app

    logger = logging.getLogger(__name__)
    logger.info(f"Starting API server on {settings.api_host}:{settings.api_port}...")

    config = uvicorn.Config(
        app,
        host=settings.api_host,
        port=settings.api_port,
        log_level="warning",  # Reduce uvicorn noise, we log requests ourselves
        access_log=False,
    )
    server = uvicorn.Server(config)
    await server.serve()


async def main():
    """Main application entry point."""
    setup_logging()
    setup_metrics()

    logger = logging.getLogger(__name__)

    logger.info("=" * 60)
    logger.info("Calendar Bot v2.0 - Enhanced")
    logger.info("Features: Slash Commands, Embeds, Buttons, n8n Integration")
    logger.info("=" * 60)

    # Log configuration
    logger.info(f"Timezone: {settings.default_timezone}")
    logger.info(f"Language: {settings.bot_language}")
    logger.info(f"API enabled: {settings.api_enabled}")

    # Validate configuration
    if not settings.discord_token:
        logger.error("DISCORD_TOKEN not configured!")
        sys.exit(1)

    # Run bot and API
    if settings.api_enabled:
        logger.info(f"Running bot + API server on port {settings.api_port}")
        await asyncio.gather(
            run_bot(),
            run_api()
        )
    else:
        logger.info("Running bot only (API disabled)")
        await run_bot()


def cli():
    """CLI entry point."""
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nShutting down...")
    except Exception as e:
        print(f"Fatal error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == '__main__':
    cli()
