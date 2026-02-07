"""
Authentication API Endpoints
Provides HTTP endpoints for user authentication.
"""

import logging
import time
from typing import Optional
from collections import defaultdict

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from src.database import get_db_session
from src.core.auth import AuthService, User, hash_token

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/auth", tags=["Authentication"])


# =============================================================================
# RATE LIMITING
# =============================================================================

class RateLimiter:
    """Simple in-memory rate limiter."""
    
    def __init__(self):
        self.attempts = defaultdict(list)  # IP -> list of timestamps
        self.lockouts = {}  # IP -> lockout expiry timestamp
    
    def _clean_old_attempts(self, ip: str, window_seconds: int):
        """Remove attempts older than the window."""
        now = time.time()
        self.attempts[ip] = [t for t in self.attempts[ip] if now - t < window_seconds]
    
    def is_rate_limited(
        self, 
        ip: str, 
        max_attempts: int = 5, 
        window_seconds: int = 60,
        lockout_seconds: int = 300
    ) -> tuple[bool, int]:
        """
        Check if IP is rate limited.
        Returns (is_limited, retry_after_seconds).
        """
        now = time.time()
        
        # Check if currently locked out
        if ip in self.lockouts:
            if now < self.lockouts[ip]:
                return True, int(self.lockouts[ip] - now)
            else:
                del self.lockouts[ip]
        
        # Clean old attempts and check
        self._clean_old_attempts(ip, window_seconds)
        
        if len(self.attempts[ip]) >= max_attempts:
            # Lock out the IP
            self.lockouts[ip] = now + lockout_seconds
            return True, lockout_seconds
        
        return False, 0
    
    def record_attempt(self, ip: str):
        """Record an authentication attempt."""
        self.attempts[ip].append(time.time())
    
    def clear_attempts(self, ip: str):
        """Clear attempts after successful login."""
        self.attempts.pop(ip, None)
        self.lockouts.pop(ip, None)


# Global rate limiter instance
rate_limiter = RateLimiter()


async def check_rate_limit(request: Request):
    """Dependency to check rate limit before auth operations."""
    ip = get_client_ip(request)
    is_limited, retry_after = rate_limiter.is_rate_limited(
        ip, 
        max_attempts=10,  # 10 attempts
        window_seconds=60,  # per minute
        lockout_seconds=300  # 5 min lockout
    )
    
    if is_limited:
        raise HTTPException(
            status_code=429,
            detail=f"Te veel pogingen. Probeer het over {retry_after} seconden opnieuw.",
            headers={"Retry-After": str(retry_after)}
        )
    
    rate_limiter.record_attempt(ip)


# =============================================================================
# PYDANTIC MODELS
# =============================================================================

class LoginRequest(BaseModel):
    email_or_username: str = Field(..., min_length=3, max_length=255)
    password: str = Field(..., min_length=1, max_length=128)


class RegisterRequest(BaseModel):
    email: str = Field(..., min_length=5)
    username: str = Field(..., min_length=3, max_length=30)
    password: str = Field(..., min_length=8)
    display_name: Optional[str] = None
    discord_id: Optional[str] = None


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(..., min_length=1)
    new_password: str = Field(..., min_length=8)


class ForgotPasswordRequest(BaseModel):
    email: str


class ProfileUpdateRequest(BaseModel):
    display_name: Optional[str] = None
    theme: Optional[str] = None
    language: Optional[str] = None
    timezone: Optional[str] = None
    discord_id: Optional[str] = None


class UserResponse(BaseModel):
    id: str
    email: str
    username: str
    display_name: Optional[str]
    discord_id: Optional[str] = None
    is_active: bool
    is_verified: bool
    theme: str
    language: str
    timezone: str
    last_login: Optional[str]
    created_at: str


class SessionResponse(BaseModel):
    id: str
    ip_address: Optional[str]
    user_agent: Optional[str]
    last_activity: Optional[str]
    is_current: bool


# =============================================================================
# HELPER FUNCTIONS
# =============================================================================

def get_client_ip(request: Request) -> str:
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def get_user_agent(request: Request) -> str:
    return request.headers.get("User-Agent", "unknown")[:500]


def user_to_response(user: User) -> UserResponse:
    return UserResponse(
        id=user.id,
        email=user.email,
        username=user.username,
        display_name=user.display_name,
        discord_id=user.discord_id,
        is_active=user.is_active,
        is_verified=user.is_verified,
        theme=user.theme,
        language=user.language,
        timezone=user.timezone,
        last_login=user.last_login.isoformat() if user.last_login else None,
        created_at=user.created_at.isoformat() if user.created_at else None,
    )


async def get_current_user(
    request: Request,
    session: AsyncSession = Depends(get_db_session),
) -> Optional[User]:
    auth_header = request.headers.get("Authorization")
    if not auth_header or not auth_header.startswith("Bearer "):
        return None
    
    token = auth_header[7:]
    auth_service = AuthService(session)
    user, _ = await auth_service.validate_session(token, get_client_ip(request))
    return user


async def require_auth(
    request: Request,
    session: AsyncSession = Depends(get_db_session),
) -> User:
    user = await get_current_user(request, session)
    if not user:
        raise HTTPException(status_code=401, detail="Niet geautoriseerd")
    return user


# =============================================================================
# ENDPOINTS
# =============================================================================

@router.post("/register")
async def register(
    request: Request,
    data: RegisterRequest,
    session: AsyncSession = Depends(get_db_session),
    _: None = Depends(check_rate_limit),  # Rate limit check
):
    auth_service = AuthService(session)
    
    user, error = await auth_service.register(
        email=data.email,
        username=data.username,
        password=data.password,
        display_name=data.display_name,
        discord_id=data.discord_id,
        ip_address=get_client_ip(request),
        user_agent=get_user_agent(request),
    )
    
    if not user:
        raise HTTPException(status_code=400, detail=error)
    
    await session.commit()
    
    # Clear rate limit on success
    rate_limiter.clear_attempts(get_client_ip(request))
    
    return {
        "success": True,
        "message": "Account aangemaakt",
        "user": user_to_response(user),
    }


@router.post("/login")
async def login(
    request: Request,
    data: LoginRequest,
    session: AsyncSession = Depends(get_db_session),
    _: None = Depends(check_rate_limit),  # Rate limit check
):
    auth_service = AuthService(session)
    
    token, user, error = await auth_service.login(
        email_or_username=data.email_or_username,
        password=data.password,
        ip_address=get_client_ip(request),
        user_agent=get_user_agent(request),
    )
    
    if not token or not user:
        raise HTTPException(status_code=401, detail=error)
    
    await session.commit()
    
    # Clear rate limit on successful login
    rate_limiter.clear_attempts(get_client_ip(request))
    
    return {
        "token": token,
        "user": user_to_response(user),
    }


@router.post("/logout")
async def logout(
    request: Request,
    session: AsyncSession = Depends(get_db_session),
):
    auth_header = request.headers.get("Authorization")
    if not auth_header or not auth_header.startswith("Bearer "):
        return {"success": True}
    
    token = auth_header[7:]
    auth_service = AuthService(session)
    
    await auth_service.logout(
        token=token,
        ip_address=get_client_ip(request),
        user_agent=get_user_agent(request),
    )
    
    await session.commit()
    return {"success": True, "message": "Uitgelogd"}


@router.post("/validate")
async def validate_session(
    request: Request,
    session: AsyncSession = Depends(get_db_session),
):
    user = await get_current_user(request, session)
    
    if not user:
        return {"valid": False}
    
    return {
        "valid": True,
        "user": user_to_response(user),
    }


@router.post("/change-password")
async def change_password(
    request: Request,
    data: ChangePasswordRequest,
    session: AsyncSession = Depends(get_db_session),
    user: User = Depends(require_auth),
):
    auth_service = AuthService(session)
    
    success, message = await auth_service.change_password(
        user_id=user.id,
        current_password=data.current_password,
        new_password=data.new_password,
        ip_address=get_client_ip(request),
        user_agent=get_user_agent(request),
    )
    
    if not success:
        raise HTTPException(status_code=400, detail=message)
    
    await session.commit()
    return {"success": True, "message": message}


@router.post("/forgot-password")
async def forgot_password(
    request: Request,
    data: ForgotPasswordRequest,
    session: AsyncSession = Depends(get_db_session),
    _: None = Depends(check_rate_limit),  # Rate limit to prevent abuse
):
    auth_service = AuthService(session)
    
    token, message = await auth_service.request_password_reset(
        email=data.email,
        ip_address=get_client_ip(request),
        user_agent=get_user_agent(request),
    )
    
    await session.commit()
    # Always return success to prevent email enumeration
    return {"success": True, "message": "Als het email adres bestaat, ontvang je een reset link."}


@router.get("/profile")
async def get_profile(
    user: User = Depends(require_auth),
):
    return {"user": user_to_response(user)}


@router.put("/profile")
async def update_profile(
    data: ProfileUpdateRequest,
    session: AsyncSession = Depends(get_db_session),
    user: User = Depends(require_auth),
):
    auth_service = AuthService(session)
    
    updated_user, message = await auth_service.update_profile(
        user_id=user.id,
        display_name=data.display_name,
        theme=data.theme,
        language=data.language,
        timezone=data.timezone,
        discord_id=data.discord_id,
    )
    
    if not updated_user:
        raise HTTPException(status_code=400, detail=message)
    
    await session.commit()
    return {"success": True, "user": user_to_response(updated_user)}


@router.get("/sessions")
async def get_sessions(
    request: Request,
    session: AsyncSession = Depends(get_db_session),
    user: User = Depends(require_auth),
):
    auth_service = AuthService(session)
    sessions = await auth_service.get_user_sessions(user.id)
    
    auth_header = request.headers.get("Authorization", "")
    current_token = auth_header[7:] if auth_header.startswith("Bearer ") else ""
    current_token_hash = hash_token(current_token) if current_token else ""
    
    return {
        "sessions": [
            SessionResponse(
                id=s.id,
                ip_address=s.ip_address,
                user_agent=s.user_agent,
                last_activity=s.last_activity.isoformat() if s.last_activity else None,
                is_current=s.token_hash == current_token_hash,
            )
            for s in sessions
        ]
    }


@router.delete("/sessions/all")
async def logout_all_sessions(
    request: Request,
    session: AsyncSession = Depends(get_db_session),
    user: User = Depends(require_auth),
):
    auth_service = AuthService(session)
    
    count = await auth_service.logout_all_sessions(
        user_id=user.id,
        ip_address=get_client_ip(request),
        user_agent=get_user_agent(request),
    )
    
    await session.commit()
    return {"success": True, "revoked_count": count}


@router.delete("/sessions/{session_id}")
async def revoke_session(
    session_id: str,
    request: Request,
    session: AsyncSession = Depends(get_db_session),
    user: User = Depends(require_auth),
):
    auth_service = AuthService(session)
    
    success = await auth_service.revoke_session(
        user_id=user.id,
        session_id=session_id,
        ip_address=get_client_ip(request),
        user_agent=get_user_agent(request),
    )
    
    if not success:
        raise HTTPException(status_code=404, detail="Sessie niet gevonden")
    
    await session.commit()
    return {"success": True}
