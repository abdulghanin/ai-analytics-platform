"""
Authentication service handling user registration, login, and token lifecycle.
"""
from datetime import datetime, timezone
from typing import Optional
from uuid import UUID

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)
from app.core.config import settings
from app.models import User, UserRole
from app.schemas import RegisterRequest, TokenResponse

logger = structlog.get_logger(__name__)


class AuthService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def register(self, request: RegisterRequest) -> User:
        """Register a new user account."""
        # Check email uniqueness
        existing_email = await self.db.scalar(
            select(User).where(User.email == request.email)
        )
        if existing_email:
            raise ValueError("Email already registered")

        # Check username uniqueness
        existing_username = await self.db.scalar(
            select(User).where(User.username == request.username)
        )
        if existing_username:
            raise ValueError("Username already taken")

        user = User(
            email=request.email,
            username=request.username,
            full_name=request.full_name,
            full_name_ar=request.full_name_ar,
            hashed_password=hash_password(request.password),
            role=UserRole.ANALYST,
            preferred_language=request.preferred_language,
            organization=request.organization,
            is_active=True,
            is_verified=False,
        )
        self.db.add(user)
        await self.db.flush()
        await self.db.refresh(user)

        logger.info("User registered", user_id=str(user.id), email=user.email)
        return user

    async def login(self, email: str, password: str) -> tuple[User, TokenResponse]:
        """Authenticate user credentials and return token pair."""
        user = await self.db.scalar(
            select(User).where(User.email == email)
        )
        if not user:
            raise ValueError("Invalid credentials")

        if not verify_password(password, user.hashed_password):
            raise ValueError("Invalid credentials")

        if not user.is_active:
            raise ValueError("Account is disabled")

        # Update last login timestamp
        user.last_login_at = datetime.now(timezone.utc)
        await self.db.flush()

        tokens = self._generate_tokens(user)
        logger.info("User logged in", user_id=str(user.id))
        return user, tokens

    async def refresh_tokens(self, refresh_token: str) -> TokenResponse:
        """Exchange a valid refresh token for new access + refresh token pair."""
        try:
            payload = decode_token(refresh_token)
            if payload.get("type") != "refresh":
                raise ValueError("Invalid token type")

            user_id = UUID(payload["sub"])
        except Exception:
            raise ValueError("Invalid or expired refresh token")

        user = await self.db.get(User, user_id)
        if not user or not user.is_active:
            raise ValueError("User not found or inactive")

        return self._generate_tokens(user)

    async def get_current_user(self, token: str) -> User:
        """Validate access token and return the authenticated user."""
        try:
            payload = decode_token(token)
            if payload.get("type") != "access":
                raise ValueError("Invalid token type")
            user_id = UUID(payload["sub"])
        except Exception:
            raise ValueError("Invalid or expired access token")

        user = await self.db.get(User, user_id)
        if not user or not user.is_active:
            raise ValueError("User not found or inactive")

        return user

    def _generate_tokens(self, user: User) -> TokenResponse:
        """Generate access + refresh token pair for a user."""
        extra = {"role": user.role.value, "lang": user.preferred_language.value}
        access_token = create_access_token(user.id, extra_data=extra)
        refresh_token = create_refresh_token(user.id)

        return TokenResponse(
            access_token=access_token,
            refresh_token=refresh_token,
            token_type="bearer",
            expires_in=settings.JWT_ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        )
