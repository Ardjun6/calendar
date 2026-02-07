"""
Authentication Service Module
Handles user registration, login, sessions, and security.
"""

import hashlib
import secrets
import logging
from datetime import datetime, timedelta, timezone
from typing import Optional, Tuple
from uuid import uuid4

from sqlalchemy import select, update, delete, and_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy import String, Text, Boolean, Integer, DateTime, ForeignKey, JSON, Index, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID

from src.database.models import Base

logger = logging.getLogger(__name__)


# =============================================================================
# CONFIGURATION
# =============================================================================

class AuthConfig:
    """Authentication configuration."""
    
    # Password requirements
    MIN_PASSWORD_LENGTH = 8
    REQUIRE_UPPERCASE = True
    REQUIRE_LOWERCASE = True
    REQUIRE_DIGIT = True
    REQUIRE_SPECIAL = True
    SPECIAL_CHARS = "!@#$%^&*()_+-=[]{}|;:,.<>?"
    
    # Session settings
    SESSION_DURATION_HOURS = 24 * 7  # 7 days
    SESSION_EXTEND_ON_ACTIVITY = True
    
    # Security settings
    MAX_FAILED_LOGIN_ATTEMPTS = 5
    LOCKOUT_DURATION_MINUTES = 30
    
    # Token settings
    VERIFICATION_TOKEN_HOURS = 24
    RESET_TOKEN_HOURS = 1
    
    # Rate limiting
    LOGIN_RATE_LIMIT_ATTEMPTS = 10
    LOGIN_RATE_LIMIT_MINUTES = 15


# =============================================================================
# MODELS
# =============================================================================

def _now_utc_naive() -> datetime:
    """Get current UTC time as naive datetime."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class User(Base):
    """User model for authentication."""
    
    __tablename__ = "users"
    
    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    email: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    username: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    display_name: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    avatar_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    discord_id: Mapped[Optional[str]] = mapped_column(String(30), nullable=True, unique=True)
    
    # Status
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    
    # Preferences
    theme: Mapped[str] = mapped_column(String(20), default='dark', nullable=False)
    language: Mapped[str] = mapped_column(String(10), default='nl', nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), default='Europe/Amsterdam', nullable=False)
    
    # Security
    last_login: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    failed_login_attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    locked_until: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    
    # Tokens
    verification_token: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    verification_token_expires: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    reset_token: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    reset_token_expires: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    
    # Timestamps
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now_utc_naive, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now_utc_naive, onupdate=_now_utc_naive, nullable=False)
    
    __table_args__ = (
        Index("idx_users_email", "email"),
        Index("idx_users_username", "username"),
        Index("idx_users_is_active", "is_active"),
    )
    
    def to_dict(self) -> dict:
        """Convert user to dictionary (excludes sensitive data)."""
        return {
            "id": self.id,
            "email": self.email,
            "username": self.username,
            "display_name": self.display_name,
            "avatar_url": self.avatar_url,
            "discord_id": self.discord_id,
            "is_active": self.is_active,
            "is_verified": self.is_verified,
            "is_admin": self.is_admin,
            "theme": self.theme,
            "language": self.language,
            "timezone": self.timezone,
            "last_login": self.last_login.isoformat() if self.last_login else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class Session(Base):
    """Session model for user sessions."""
    
    __tablename__ = "sessions"
    
    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    user_id: Mapped[str] = mapped_column(UUID(as_uuid=False), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    ip_address: Mapped[Optional[str]] = mapped_column(String(45), nullable=True)
    user_agent: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now_utc_naive, nullable=False)
    last_activity: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    
    __table_args__ = (
        Index("idx_sessions_user_id", "user_id"),
        Index("idx_sessions_token_hash", "token_hash"),
        Index("idx_sessions_expires", "expires_at"),
    )


class AuditLog(Base):
    """Audit log for security tracking."""
    
    __tablename__ = "audit_log"
    
    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    user_id: Mapped[Optional[str]] = mapped_column(UUID(as_uuid=False), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    action: Mapped[str] = mapped_column(String(100), nullable=False)
    resource_type: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    resource_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    ip_address: Mapped[Optional[str]] = mapped_column(String(45), nullable=True)
    user_agent: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    details: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now_utc_naive, nullable=False)
    
    __table_args__ = (
        Index("idx_audit_user_id", "user_id"),
        Index("idx_audit_action", "action"),
        Index("idx_audit_created", "created_at"),
    )


# =============================================================================
# SECURITY UTILITIES
# =============================================================================

def hash_password(password: str) -> str:
    """
    Hash a password using PBKDF2-SHA256 with salt.
    
    Note: In production, consider using bcrypt or argon2.
    PBKDF2 is used here for stdlib compatibility.
    """
    import hashlib
    salt = secrets.token_bytes(32)
    # Use PBKDF2 with 100,000 iterations for security
    key = hashlib.pbkdf2_hmac(
        'sha256',
        password.encode('utf-8'),
        salt,
        iterations=100000,
        dklen=32
    )
    # Store as salt$iterations$hash (all hex encoded)
    return f"{salt.hex()}$100000${key.hex()}"


def verify_password(password: str, password_hash: str) -> bool:
    """Verify a password against its hash using constant-time comparison."""
    import hashlib
    try:
        parts = password_hash.split('$')
        if len(parts) != 3:
            return False
        
        salt = bytes.fromhex(parts[0])
        iterations = int(parts[1])
        stored_hash = parts[2]
        
        # Recompute hash
        computed_key = hashlib.pbkdf2_hmac(
            'sha256',
            password.encode('utf-8'),
            salt,
            iterations=iterations,
            dklen=32
        )
        
        return secrets.compare_digest(computed_key.hex(), stored_hash)
    except (ValueError, AttributeError, IndexError):
        return False


def generate_token() -> str:
    """Generate a secure random token."""
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    """Hash a token for storage."""
    return hashlib.sha256(token.encode()).hexdigest()


def validate_password(password: str) -> Tuple[bool, str]:
    """Validate password meets requirements."""
    if len(password) < AuthConfig.MIN_PASSWORD_LENGTH:
        return False, f"Wachtwoord moet minimaal {AuthConfig.MIN_PASSWORD_LENGTH} tekens bevatten"
    
    if AuthConfig.REQUIRE_UPPERCASE and not any(c.isupper() for c in password):
        return False, "Wachtwoord moet minimaal één hoofdletter bevatten"
    
    if AuthConfig.REQUIRE_LOWERCASE and not any(c.islower() for c in password):
        return False, "Wachtwoord moet minimaal één kleine letter bevatten"
    
    if AuthConfig.REQUIRE_DIGIT and not any(c.isdigit() for c in password):
        return False, "Wachtwoord moet minimaal één cijfer bevatten"
    
    if AuthConfig.REQUIRE_SPECIAL and not any(c in AuthConfig.SPECIAL_CHARS for c in password):
        return False, f"Wachtwoord moet minimaal één speciaal teken bevatten ({AuthConfig.SPECIAL_CHARS})"
    
    return True, "OK"


def validate_email(email: str) -> bool:
    """Basic email validation."""
    import re
    pattern = r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$'
    return bool(re.match(pattern, email))


def validate_username(username: str) -> Tuple[bool, str]:
    """Validate username."""
    import re
    
    if len(username) < 3:
        return False, "Gebruikersnaam moet minimaal 3 tekens bevatten"
    
    if len(username) > 30:
        return False, "Gebruikersnaam mag maximaal 30 tekens bevatten"
    
    if not re.match(r'^[a-zA-Z0-9_]+$', username):
        return False, "Gebruikersnaam mag alleen letters, cijfers en underscores bevatten"
    
    return True, "OK"


# =============================================================================
# AUTHENTICATION SERVICE
# =============================================================================

class AuthService:
    """Authentication service for user management."""
    
    def __init__(self, session: AsyncSession):
        self.session = session
    
    async def register(
        self,
        email: str,
        username: str,
        password: str,
        display_name: Optional[str] = None,
        discord_id: Optional[str] = None,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
    ) -> Tuple[Optional[User], str]:
        """
        Register a new user.
        Returns (user, error_message). User is None if registration failed.
        """
        # Validate email
        if not validate_email(email):
            return None, "Ongeldig email adres"
        
        # Validate username
        valid, msg = validate_username(username)
        if not valid:
            return None, msg
        
        # Validate password
        valid, msg = validate_password(password)
        if not valid:
            return None, msg
        
        # Check if email exists
        result = await self.session.execute(
            select(User).where(User.email == email.lower())
        )
        if result.scalar_one_or_none():
            return None, "Email is al in gebruik"
        
        # Check if username exists
        result = await self.session.execute(
            select(User).where(User.username == username.lower())
        )
        if result.scalar_one_or_none():
            return None, "Gebruikersnaam is al in gebruik"
        
        # Check if discord_id exists (if provided)
        if discord_id:
            discord_id = discord_id.strip()
            if not discord_id.isdigit():
                return None, "Discord ID moet een numeriek ID zijn"
            result = await self.session.execute(
                select(User).where(User.discord_id == discord_id)
            )
            if result.scalar_one_or_none():
                return None, "Dit Discord ID is al gekoppeld aan een ander account"
        
        # Create user
        user = User(
            email=email.lower(),
            username=username.lower(),
            password_hash=hash_password(password),
            display_name=display_name or username,
            discord_id=discord_id or None,
            verification_token=generate_token(),
            verification_token_expires=_now_utc_naive() + timedelta(hours=AuthConfig.VERIFICATION_TOKEN_HOURS),
        )
        
        self.session.add(user)
        await self.session.flush()
        
        # Log the registration
        await self._log_action(
            user_id=user.id,
            action="register",
            ip_address=ip_address,
            user_agent=user_agent,
            details={"email": email, "username": username}
        )
        
        logger.info(f"User registered: {username} ({email})")
        return user, "OK"
    
    async def login(
        self,
        email_or_username: str,
        password: str,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
    ) -> Tuple[Optional[str], Optional[User], str]:
        """
        Login a user.
        Returns (session_token, user, error_message).
        """
        # Find user by email or username
        identifier = email_or_username.lower()
        result = await self.session.execute(
            select(User).where(
                (User.email == identifier) | (User.username == identifier)
            )
        )
        user = result.scalar_one_or_none()
        
        if not user:
            # Log failed attempt
            await self._log_action(
                action="login_failed",
                ip_address=ip_address,
                user_agent=user_agent,
                details={"identifier": identifier, "reason": "user_not_found"}
            )
            return None, None, "Ongeldige inloggegevens"
        
        # Check if account is locked
        if user.locked_until and user.locked_until > _now_utc_naive():
            remaining = (user.locked_until - _now_utc_naive()).seconds // 60
            await self._log_action(
                user_id=user.id,
                action="login_blocked",
                ip_address=ip_address,
                user_agent=user_agent,
                details={"reason": "account_locked", "remaining_minutes": remaining}
            )
            return None, None, f"Account is geblokkeerd. Probeer het over {remaining} minuten opnieuw."
        
        # Check if account is active
        if not user.is_active:
            await self._log_action(
                user_id=user.id,
                action="login_failed",
                ip_address=ip_address,
                user_agent=user_agent,
                details={"reason": "account_inactive"}
            )
            return None, None, "Account is gedeactiveerd"
        
        # Verify password
        if not verify_password(password, user.password_hash):
            # Increment failed attempts
            user.failed_login_attempts += 1
            
            # Lock account if too many failed attempts
            if user.failed_login_attempts >= AuthConfig.MAX_FAILED_LOGIN_ATTEMPTS:
                user.locked_until = _now_utc_naive() + timedelta(minutes=AuthConfig.LOCKOUT_DURATION_MINUTES)
                await self._log_action(
                    user_id=user.id,
                    action="account_locked",
                    ip_address=ip_address,
                    user_agent=user_agent,
                    details={"failed_attempts": user.failed_login_attempts}
                )
            else:
                await self._log_action(
                    user_id=user.id,
                    action="login_failed",
                    ip_address=ip_address,
                    user_agent=user_agent,
                    details={"reason": "invalid_password", "failed_attempts": user.failed_login_attempts}
                )
            
            await self.session.flush()
            return None, None, "Ongeldige inloggegevens"
        
        # Success! Reset failed attempts and update last login
        user.failed_login_attempts = 0
        user.locked_until = None
        user.last_login = _now_utc_naive()
        
        # Create session
        token = generate_token()
        session = Session(
            user_id=user.id,
            token_hash=hash_token(token),
            ip_address=ip_address,
            user_agent=user_agent,
            expires_at=_now_utc_naive() + timedelta(hours=AuthConfig.SESSION_DURATION_HOURS),
            last_activity=_now_utc_naive(),
        )
        self.session.add(session)
        
        await self._log_action(
            user_id=user.id,
            action="login_success",
            ip_address=ip_address,
            user_agent=user_agent,
        )
        
        await self.session.flush()
        logger.info(f"User logged in: {user.username}")
        return token, user, "OK"
    
    async def validate_session(
        self,
        token: str,
        ip_address: Optional[str] = None,
    ) -> Tuple[Optional[User], Optional[Session]]:
        """
        Validate a session token.
        Returns (user, session) or (None, None) if invalid.
        """
        token_hash = hash_token(token)
        
        result = await self.session.execute(
            select(Session).where(
                and_(
                    Session.token_hash == token_hash,
                    Session.expires_at > _now_utc_naive()
                )
            )
        )
        session_obj = result.scalar_one_or_none()
        
        if not session_obj:
            return None, None
        
        # Get user
        result = await self.session.execute(
            select(User).where(
                and_(
                    User.id == session_obj.user_id,
                    User.is_active == True
                )
            )
        )
        user = result.scalar_one_or_none()
        
        if not user:
            return None, None
        
        # Update last activity and extend session if configured
        session_obj.last_activity = _now_utc_naive()
        if AuthConfig.SESSION_EXTEND_ON_ACTIVITY:
            session_obj.expires_at = _now_utc_naive() + timedelta(hours=AuthConfig.SESSION_DURATION_HOURS)
        
        await self.session.flush()
        return user, session_obj
    
    async def logout(
        self,
        token: str,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
    ) -> bool:
        """Logout a user by invalidating their session."""
        token_hash = hash_token(token)
        
        result = await self.session.execute(
            select(Session).where(Session.token_hash == token_hash)
        )
        session_obj = result.scalar_one_or_none()
        
        if session_obj:
            user_id = session_obj.user_id
            await self.session.delete(session_obj)
            
            await self._log_action(
                user_id=user_id,
                action="logout",
                ip_address=ip_address,
                user_agent=user_agent,
            )
            
            await self.session.flush()
            return True
        
        return False
    
    async def logout_all_sessions(
        self,
        user_id: str,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
    ) -> int:
        """Logout all sessions for a user."""
        result = await self.session.execute(
            delete(Session).where(Session.user_id == user_id)
        )
        
        await self._log_action(
            user_id=user_id,
            action="logout_all",
            ip_address=ip_address,
            user_agent=user_agent,
        )
        
        await self.session.flush()
        return result.rowcount
    
    async def change_password(
        self,
        user_id: str,
        current_password: str,
        new_password: str,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
    ) -> Tuple[bool, str]:
        """Change user password."""
        result = await self.session.execute(
            select(User).where(User.id == user_id)
        )
        user = result.scalar_one_or_none()
        
        if not user:
            return False, "Gebruiker niet gevonden"
        
        # Verify current password
        if not verify_password(current_password, user.password_hash):
            await self._log_action(
                user_id=user_id,
                action="password_change_failed",
                ip_address=ip_address,
                user_agent=user_agent,
                details={"reason": "invalid_current_password"}
            )
            return False, "Huidig wachtwoord is onjuist"
        
        # Validate new password
        valid, msg = validate_password(new_password)
        if not valid:
            return False, msg
        
        # Update password
        user.password_hash = hash_password(new_password)
        
        await self._log_action(
            user_id=user_id,
            action="password_changed",
            ip_address=ip_address,
            user_agent=user_agent,
        )
        
        await self.session.flush()
        logger.info(f"Password changed for user: {user.username}")
        return True, "Wachtwoord succesvol gewijzigd"
    
    async def request_password_reset(
        self,
        email: str,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
    ) -> Tuple[Optional[str], str]:
        """
        Request a password reset.
        Returns (reset_token, message).
        """
        result = await self.session.execute(
            select(User).where(User.email == email.lower())
        )
        user = result.scalar_one_or_none()
        
        # Always return success to prevent email enumeration
        if not user:
            return None, "Als dit email adres bekend is, ontvang je een reset link."
        
        # Generate reset token
        token = generate_token()
        user.reset_token = hash_token(token)
        user.reset_token_expires = _now_utc_naive() + timedelta(hours=AuthConfig.RESET_TOKEN_HOURS)
        
        await self._log_action(
            user_id=user.id,
            action="password_reset_requested",
            ip_address=ip_address,
            user_agent=user_agent,
        )
        
        await self.session.flush()
        return token, "Reset link verzonden naar je email adres."
    
    async def reset_password(
        self,
        token: str,
        new_password: str,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
    ) -> Tuple[bool, str]:
        """Reset password using reset token."""
        token_hash = hash_token(token)
        
        result = await self.session.execute(
            select(User).where(
                and_(
                    User.reset_token == token_hash,
                    User.reset_token_expires > _now_utc_naive()
                )
            )
        )
        user = result.scalar_one_or_none()
        
        if not user:
            return False, "Ongeldige of verlopen reset link"
        
        # Validate new password
        valid, msg = validate_password(new_password)
        if not valid:
            return False, msg
        
        # Update password and clear reset token
        user.password_hash = hash_password(new_password)
        user.reset_token = None
        user.reset_token_expires = None
        user.failed_login_attempts = 0
        user.locked_until = None
        
        # Invalidate all sessions for security
        await self.session.execute(
            delete(Session).where(Session.user_id == user.id)
        )
        
        await self._log_action(
            user_id=user.id,
            action="password_reset_completed",
            ip_address=ip_address,
            user_agent=user_agent,
        )
        
        await self.session.flush()
        logger.info(f"Password reset for user: {user.username}")
        return True, "Wachtwoord succesvol gereset. Je kunt nu inloggen."
    
    async def update_profile(
        self,
        user_id: str,
        display_name: Optional[str] = None,
        theme: Optional[str] = None,
        language: Optional[str] = None,
        timezone: Optional[str] = None,
        discord_id: Optional[str] = None,
    ) -> Tuple[Optional[User], str]:
        """Update user profile."""
        result = await self.session.execute(
            select(User).where(User.id == user_id)
        )
        user = result.scalar_one_or_none()
        
        if not user:
            return None, "Gebruiker niet gevonden"
        
        if display_name is not None:
            user.display_name = display_name
        if theme is not None and theme in ['light', 'dark', 'auto']:
            user.theme = theme
        if language is not None:
            user.language = language
        if timezone is not None:
            user.timezone = timezone
        if discord_id is not None:
            discord_id = discord_id.strip()
            if discord_id == '':
                user.discord_id = None
            elif not discord_id.isdigit():
                return None, "Discord ID moet een numeriek ID zijn"
            else:
                # Check uniqueness
                existing = await self.session.execute(
                    select(User).where(
                        and_(User.discord_id == discord_id, User.id != user_id)
                    )
                )
                if existing.scalar_one_or_none():
                    return None, "Dit Discord ID is al gekoppeld aan een ander account"
                user.discord_id = discord_id
        
        await self.session.flush()
        return user, "Profiel bijgewerkt"
    
    async def get_user_sessions(self, user_id: str) -> list[Session]:
        """Get all active sessions for a user."""
        result = await self.session.execute(
            select(Session).where(
                and_(
                    Session.user_id == user_id,
                    Session.expires_at > _now_utc_naive()
                )
            ).order_by(Session.last_activity.desc())
        )
        return list(result.scalars().all())
    
    async def revoke_session(
        self,
        user_id: str,
        session_id: str,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
    ) -> bool:
        """Revoke a specific session."""
        result = await self.session.execute(
            delete(Session).where(
                and_(
                    Session.id == session_id,
                    Session.user_id == user_id
                )
            )
        )
        
        if result.rowcount > 0:
            await self._log_action(
                user_id=user_id,
                action="session_revoked",
                ip_address=ip_address,
                user_agent=user_agent,
                details={"session_id": session_id}
            )
            await self.session.flush()
            return True
        
        return False
    
    async def _log_action(
        self,
        action: str,
        user_id: Optional[str] = None,
        resource_type: Optional[str] = None,
        resource_id: Optional[str] = None,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
        details: Optional[dict] = None,
    ):
        """Log an action to the audit log."""
        log = AuditLog(
            user_id=user_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            ip_address=ip_address,
            user_agent=user_agent,
            details=details,
        )
        self.session.add(log)
    
    async def cleanup_expired_sessions(self) -> int:
        """Remove expired sessions."""
        result = await self.session.execute(
            delete(Session).where(Session.expires_at < _now_utc_naive())
        )
        await self.session.flush()
        return result.rowcount


# =============================================================================
# EXPORT
# =============================================================================

__all__ = [
    'AuthConfig',
    'AuthService',
    'User',
    'Session',
    'AuditLog',
    'hash_password',
    'verify_password',
    'validate_password',
    'validate_email',
    'validate_username',
    'generate_token',
    'hash_token',
]
