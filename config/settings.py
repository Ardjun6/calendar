"""
Configuration management for the Calendar Application.
Uses pydantic-settings for validation and type safety.
Enhanced with n8n integration support.
"""

from functools import lru_cache
from typing import Optional
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore"
    )

    # Database
    database_url: str = Field(
        default="postgresql://calendar:calendar@localhost:5432/calendar_db",
        description="PostgreSQL connection string"
    )

    # Discord
    discord_token: str = Field(
        default="",
        description="Discord bot token"
    )
    notification_channel_id: Optional[str] = Field(
        default=None,
        description="Channel for automated notifications"
    )
    allowed_channel_ids: str = Field(
        default="",
        description="Comma-separated channel IDs"
    )
    allowed_user_ids: str = Field(
        default="",
        description="Comma-separated user IDs for admin commands"
    )

    # Timezone & Locale
    default_timezone: str = Field(
        default="Europe/Amsterdam",
        description="Default IANA timezone"
    )
    bot_language: str = Field(
        default="nl",
        description="Bot response language"
    )

    # iCal Settings
    ical_sync_interval: int = Field(
        default=30,
        description="Minutes between iCal syncs"
    )
    max_ical_sources: int = Field(
        default=10,
        description="Maximum iCal sources per user"
    )
    ical_lookahead_days: int = Field(
        default=90,
        description="Days to look ahead when syncing"
    )

    # Notifications
    default_reminder_minutes: int = Field(
        default=15,
        description="Default reminder lead time"
    )
    reminders_enabled: bool = Field(
        default=True,
        description="Enable automatic reminders"
    )
    change_notifications_enabled: bool = Field(
        default=True,
        description="Notify on event changes"
    )

    # API Server (for n8n integration)
    api_enabled: bool = Field(
        default=True,
        description="Enable REST API server"
    )
    api_host: str = Field(
        default="0.0.0.0",
        description="API server host"
    )
    api_port: int = Field(
        default=8080,
        description="API server port"
    )
    api_token: Optional[str] = Field(
        default=None,
        description="API authentication token"
    )
    api_webhook_secret: Optional[str] = Field(
        default=None,
        description="Secret for incoming webhooks from n8n"
    )

    # n8n Integration
    n8n_base_url: Optional[str] = Field(
        default=None,
        description="n8n instance URL for callbacks"
    )
    n8n_webhook_url: Optional[str] = Field(
        default=None,
        description="n8n webhook URL for event notifications"
    )

    # Logging
    log_level: str = Field(
        default="INFO",
        description="Logging level"
    )
    log_format: str = Field(
        default="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        description="Log format string"
    )

    # Feature Flags
    use_slash_commands: bool = Field(
        default=True,
        description="Enable Discord slash commands"
    )
    use_embeds: bool = Field(
        default=True,
        description="Use rich embeds for responses"
    )
    use_buttons: bool = Field(
        default=True,
        description="Use interactive buttons"
    )

    @property
    def allowed_channels(self) -> list[str]:
        """Parse allowed channel IDs into a list."""
        if not self.allowed_channel_ids:
            return []
        return [c.strip() for c in self.allowed_channel_ids.split(",") if c.strip()]

    @property
    def allowed_users(self) -> list[str]:
        """Parse allowed user IDs into a list."""
        if not self.allowed_user_ids:
            return []
        return [u.strip() for u in self.allowed_user_ids.split(",") if u.strip()]


@lru_cache()
def get_settings() -> Settings:
    """Get cached settings instance."""
    return Settings()


# Convenience export
settings = get_settings()
