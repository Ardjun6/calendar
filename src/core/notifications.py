"""
Email Notification Service
Handles sending email notifications for events and reminders.
"""

import asyncio
import logging
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from datetime import datetime, timedelta, timezone
from typing import Optional, List
from dataclasses import dataclass
from enum import Enum
import os

from jinja2 import Template

logger = logging.getLogger(__name__)


class NotificationType(str, Enum):
    """Types of email notifications."""
    EVENT_REMINDER = "event_reminder"
    EVENT_INVITATION = "event_invitation"
    EVENT_UPDATED = "event_updated"
    EVENT_CANCELLED = "event_cancelled"
    DAILY_DIGEST = "daily_digest"
    WEEKLY_DIGEST = "weekly_digest"
    WELCOME = "welcome"
    PASSWORD_RESET = "password_reset"
    ACCOUNT_VERIFICATION = "account_verification"


@dataclass
class EmailConfig:
    """Email server configuration."""
    smtp_host: str = os.getenv("SMTP_HOST", "smtp.gmail.com")
    smtp_port: int = int(os.getenv("SMTP_PORT", "587"))
    smtp_user: str = os.getenv("SMTP_USER", "")
    smtp_password: str = os.getenv("SMTP_PASSWORD", "")
    from_email: str = os.getenv("FROM_EMAIL", "calendar@example.com")
    from_name: str = os.getenv("FROM_NAME", "Calendar Bot")
    use_tls: bool = os.getenv("SMTP_USE_TLS", "true").lower() == "true"
    
    @property
    def is_configured(self) -> bool:
        return bool(self.smtp_user and self.smtp_password)


# Email templates
TEMPLATES = {
    NotificationType.EVENT_REMINDER: """
<!DOCTYPE html>
<html>
<head>
    <style>
        body { font-family: 'Segoe UI', Arial, sans-serif; line-height: 1.6; color: #333; }
        .container { max-width: 600px; margin: 0 auto; padding: 20px; }
        .header { background: linear-gradient(135deg, #6366f1, #8b5cf6); color: white; padding: 30px; border-radius: 12px 12px 0 0; }
        .content { background: #f8fafc; padding: 30px; border-radius: 0 0 12px 12px; }
        .event-card { background: white; padding: 20px; border-radius: 8px; margin: 20px 0; box-shadow: 0 2px 4px rgba(0,0,0,0.1); }
        .event-title { font-size: 24px; font-weight: 600; color: #1e293b; margin-bottom: 15px; }
        .event-detail { display: flex; align-items: center; margin: 10px 0; color: #64748b; }
        .event-detail svg { margin-right: 10px; }
        .btn { display: inline-block; background: #6366f1; color: white; padding: 12px 24px; border-radius: 8px; text-decoration: none; font-weight: 500; }
        .footer { text-align: center; margin-top: 30px; color: #94a3b8; font-size: 14px; }
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <h1>📅 Herinnering</h1>
            <p>Je hebt een aankomend event</p>
        </div>
        <div class="content">
            <div class="event-card">
                <div class="event-title">{{ event.title }}</div>
                <div class="event-detail">
                    🕐 {{ event.start_time.strftime('%A %d %B %Y om %H:%M') }}
                </div>
                {% if event.location %}
                <div class="event-detail">
                    📍 {{ event.location }}
                </div>
                {% endif %}
                {% if event.description %}
                <div class="event-detail">
                    📝 {{ event.description[:200] }}{% if event.description|length > 200 %}...{% endif %}
                </div>
                {% endif %}
            </div>
            <p>Dit event begint over <strong>{{ minutes_until }} minuten</strong>.</p>
            <a href="{{ dashboard_url }}" class="btn">Open Dashboard</a>
        </div>
        <div class="footer">
            <p>Calendar Bot - Je persoonlijke agenda assistant</p>
        </div>
    </div>
</body>
</html>
""",

    NotificationType.DAILY_DIGEST: """
<!DOCTYPE html>
<html>
<head>
    <style>
        body { font-family: 'Segoe UI', Arial, sans-serif; line-height: 1.6; color: #333; }
        .container { max-width: 600px; margin: 0 auto; padding: 20px; }
        .header { background: linear-gradient(135deg, #6366f1, #8b5cf6); color: white; padding: 30px; border-radius: 12px 12px 0 0; }
        .content { background: #f8fafc; padding: 30px; border-radius: 0 0 12px 12px; }
        .event-item { background: white; padding: 15px; border-radius: 8px; margin: 10px 0; border-left: 4px solid {{ event.color or '#6366f1' }}; }
        .event-time { font-size: 14px; color: #6366f1; font-weight: 600; }
        .event-title { font-size: 16px; font-weight: 500; color: #1e293b; }
        .no-events { text-align: center; padding: 40px; color: #94a3b8; }
        .btn { display: inline-block; background: #6366f1; color: white; padding: 12px 24px; border-radius: 8px; text-decoration: none; font-weight: 500; }
        .footer { text-align: center; margin-top: 30px; color: #94a3b8; font-size: 14px; }
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <h1>📋 Dagelijks Overzicht</h1>
            <p>{{ date.strftime('%A %d %B %Y') }}</p>
        </div>
        <div class="content">
            <h2>Je planning voor vandaag</h2>
            {% if events %}
                {% for event in events %}
                <div class="event-item">
                    <div class="event-time">{{ event.start_time.strftime('%H:%M') }} - {{ event.end_time.strftime('%H:%M') }}</div>
                    <div class="event-title">{{ event.title }}</div>
                    {% if event.location %}<div style="color: #64748b; font-size: 14px;">📍 {{ event.location }}</div>{% endif %}
                </div>
                {% endfor %}
            {% else %}
                <div class="no-events">
                    <p>🎉 Geen events vandaag!</p>
                    <p>Geniet van je vrije dag.</p>
                </div>
            {% endif %}
            <div style="margin-top: 30px;">
                <a href="{{ dashboard_url }}" class="btn">Open Dashboard</a>
            </div>
        </div>
        <div class="footer">
            <p>Calendar Bot - Je persoonlijke agenda assistant</p>
            <p><a href="{{ unsubscribe_url }}">Uitschrijven van dagelijkse mails</a></p>
        </div>
    </div>
</body>
</html>
""",

    NotificationType.WELCOME: """
<!DOCTYPE html>
<html>
<head>
    <style>
        body { font-family: 'Segoe UI', Arial, sans-serif; line-height: 1.6; color: #333; }
        .container { max-width: 600px; margin: 0 auto; padding: 20px; }
        .header { background: linear-gradient(135deg, #6366f1, #8b5cf6); color: white; padding: 40px; border-radius: 12px 12px 0 0; text-align: center; }
        .content { background: #f8fafc; padding: 30px; border-radius: 0 0 12px 12px; }
        .feature { display: flex; align-items: start; margin: 20px 0; }
        .feature-icon { font-size: 24px; margin-right: 15px; }
        .feature-text h3 { margin: 0 0 5px 0; color: #1e293b; }
        .feature-text p { margin: 0; color: #64748b; }
        .btn { display: inline-block; background: #6366f1; color: white; padding: 14px 28px; border-radius: 8px; text-decoration: none; font-weight: 600; }
        .footer { text-align: center; margin-top: 30px; color: #94a3b8; font-size: 14px; }
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <h1>🎉 Welkom bij Calendar Bot!</h1>
            <p>Hallo {{ username }}, fijn dat je er bent!</p>
        </div>
        <div class="content">
            <p>Je account is succesvol aangemaakt. Hier zijn een paar dingen die je kunt doen:</p>
            
            <div class="feature">
                <span class="feature-icon">📅</span>
                <div class="feature-text">
                    <h3>Events Beheren</h3>
                    <p>Maak, bewerk en organiseer al je afspraken op één plek.</p>
                </div>
            </div>
            
            <div class="feature">
                <span class="feature-icon">🔔</span>
                <div class="feature-text">
                    <h3>Herinneringen</h3>
                    <p>Ontvang notificaties via email of Discord voor je events.</p>
                </div>
            </div>
            
            <div class="feature">
                <span class="feature-icon">👥</span>
                <div class="feature-text">
                    <h3>Samenwerken</h3>
                    <p>Deel kalenders en werk samen met je team in real-time.</p>
                </div>
            </div>
            
            <div class="feature">
                <span class="feature-icon">📊</span>
                <div class="feature-text">
                    <h3>Analytics</h3>
                    <p>Krijg inzicht in hoe je je tijd besteedt.</p>
                </div>
            </div>
            
            <div style="text-align: center; margin-top: 30px;">
                <a href="{{ dashboard_url }}" class="btn">Ga naar Dashboard</a>
            </div>
        </div>
        <div class="footer">
            <p>Vragen? Reply op deze email of bekijk onze documentatie.</p>
        </div>
    </div>
</body>
</html>
""",

    NotificationType.PASSWORD_RESET: """
<!DOCTYPE html>
<html>
<head>
    <style>
        body { font-family: 'Segoe UI', Arial, sans-serif; line-height: 1.6; color: #333; }
        .container { max-width: 600px; margin: 0 auto; padding: 20px; }
        .header { background: #f8fafc; padding: 30px; border-radius: 12px 12px 0 0; text-align: center; }
        .content { background: white; padding: 30px; border: 1px solid #e2e8f0; border-radius: 0 0 12px 12px; }
        .btn { display: inline-block; background: #6366f1; color: white; padding: 14px 28px; border-radius: 8px; text-decoration: none; font-weight: 600; }
        .warning { background: #fef3c7; border: 1px solid #f59e0b; padding: 15px; border-radius: 8px; margin: 20px 0; }
        .footer { text-align: center; margin-top: 30px; color: #94a3b8; font-size: 14px; }
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <h1>🔐 Wachtwoord Resetten</h1>
        </div>
        <div class="content">
            <p>Hallo {{ username }},</p>
            <p>We hebben een verzoek ontvangen om je wachtwoord te resetten. Klik op de onderstaande knop om een nieuw wachtwoord in te stellen:</p>
            
            <div style="text-align: center; margin: 30px 0;">
                <a href="{{ reset_url }}" class="btn">Reset Wachtwoord</a>
            </div>
            
            <div class="warning">
                <strong>⚠️ Let op:</strong> Deze link is 1 uur geldig. Als je geen wachtwoord reset hebt aangevraagd, kun je deze email negeren.
            </div>
            
            <p>Of kopieer deze link naar je browser:</p>
            <p style="background: #f1f5f9; padding: 10px; border-radius: 4px; word-break: break-all; font-size: 14px;">{{ reset_url }}</p>
        </div>
        <div class="footer">
            <p>Calendar Bot - Beveilig je account</p>
        </div>
    </div>
</body>
</html>
""",
}


class EmailService:
    """Service for sending email notifications."""
    
    def __init__(self, config: Optional[EmailConfig] = None):
        self.config = config or EmailConfig()
        self._connection = None
    
    def _get_connection(self):
        """Get or create SMTP connection."""
        if self._connection is None:
            try:
                self._connection = smtplib.SMTP(
                    self.config.smtp_host,
                    self.config.smtp_port
                )
                if self.config.use_tls:
                    self._connection.starttls()
                if self.config.smtp_user:
                    self._connection.login(
                        self.config.smtp_user,
                        self.config.smtp_password
                    )
            except Exception as e:
                logger.error(f"Failed to connect to SMTP server: {e}")
                raise
        return self._connection
    
    def _close_connection(self):
        """Close SMTP connection."""
        if self._connection:
            try:
                self._connection.quit()
            except Exception:
                pass
            self._connection = None
    
    async def send_email(
        self,
        to_email: str,
        subject: str,
        html_content: str,
        text_content: Optional[str] = None,
    ) -> bool:
        """Send an email."""
        if not self.config.is_configured:
            logger.warning("Email not configured, skipping send")
            return False
        
        try:
            msg = MIMEMultipart("alternative")
            msg["Subject"] = subject
            msg["From"] = f"{self.config.from_name} <{self.config.from_email}>"
            msg["To"] = to_email
            
            # Add text version
            if text_content:
                msg.attach(MIMEText(text_content, "plain"))
            
            # Add HTML version
            msg.attach(MIMEText(html_content, "html"))
            
            # Send in thread pool to avoid blocking
            loop = asyncio.get_event_loop()
            await loop.run_in_executor(
                None,
                self._send_sync,
                to_email,
                msg.as_string()
            )
            
            logger.info(f"Email sent to {to_email}: {subject}")
            return True
        except Exception as e:
            logger.error(f"Failed to send email to {to_email}: {e}")
            return False
    
    def _send_sync(self, to_email: str, msg_string: str):
        """Synchronous send for thread pool."""
        conn = self._get_connection()
        conn.sendmail(self.config.from_email, to_email, msg_string)
    
    async def send_notification(
        self,
        notification_type: NotificationType,
        to_email: str,
        context: dict,
    ) -> bool:
        """Send a templated notification email."""
        template_str = TEMPLATES.get(notification_type)
        if not template_str:
            logger.error(f"No template for notification type: {notification_type}")
            return False
        
        # Use Jinja2 with autoescape to prevent XSS
        from jinja2 import Environment, select_autoescape
        env = Environment(autoescape=select_autoescape(['html', 'xml']))
        template = env.from_string(template_str)
        html_content = template.render(**context)
        
        # Sanitize subject line (strip HTML)
        import re
        def strip_html(text):
            return re.sub(r'<[^>]+>', '', str(text))
        
        subjects = {
            NotificationType.EVENT_REMINDER: f"⏰ Herinnering: {strip_html(context.get('event', {}).get('title', 'Event'))}",
            NotificationType.DAILY_DIGEST: f"📋 Je planning voor {context.get('date', datetime.now()).strftime('%d %B')}",
            NotificationType.WEEKLY_DIGEST: "📅 Je wekelijkse agenda overzicht",
            NotificationType.WELCOME: "🎉 Welkom bij Calendar Bot!",
            NotificationType.PASSWORD_RESET: "🔐 Reset je wachtwoord",
            NotificationType.ACCOUNT_VERIFICATION: "✅ Verifieer je email adres",
            NotificationType.EVENT_INVITATION: f"📬 Uitnodiging: {strip_html(context.get('event', {}).get('title', 'Event'))}",
            NotificationType.EVENT_UPDATED: f"📝 Update: {strip_html(context.get('event', {}).get('title', 'Event'))}",
            NotificationType.EVENT_CANCELLED: f"❌ Geannuleerd: {strip_html(context.get('event', {}).get('title', 'Event'))}",
        }
        
        subject = subjects.get(notification_type, "Calendar Bot Notificatie")[:200]  # Limit subject length
        
        return await self.send_email(to_email, subject, html_content)


# Global email service instance
email_service = EmailService()


# =============================================================================
# REMINDER SCHEDULER
# =============================================================================

class ReminderScheduler:
    """Schedules and sends event reminders."""
    
    def __init__(self, email_service: EmailService):
        self.email_service = email_service
        self._running = False
        self._task = None
    
    async def start(self):
        """Start the reminder scheduler."""
        if self._running:
            return
        
        self._running = True
        self._task = asyncio.create_task(self._run_loop())
        logger.info("Reminder scheduler started")
    
    async def stop(self):
        """Stop the reminder scheduler."""
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        logger.info("Reminder scheduler stopped")
    
    async def _run_loop(self):
        """Main scheduler loop."""
        while self._running:
            try:
                await self._check_reminders()
            except Exception as e:
                logger.error(f"Reminder check failed: {e}")
            
            # Check every minute
            await asyncio.sleep(60)
    
    async def _check_reminders(self):
        """Check for reminders to send."""
        # This would query the database for upcoming reminders
        # For now, this is a placeholder
        pass
    
    async def schedule_reminder(
        self,
        event_id: str,
        user_email: str,
        remind_at: datetime,
        event_data: dict,
    ):
        """Schedule a reminder for an event."""
        # In a production system, this would add to a database/queue
        # For now, we'll just log it
        logger.info(f"Reminder scheduled for event {event_id} at {remind_at}")


# Global reminder scheduler
reminder_scheduler = ReminderScheduler(email_service)
