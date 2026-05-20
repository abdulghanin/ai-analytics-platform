"""
FastAPI dependency for JWT authentication and RBAC.
Used as Depends() injection in protected endpoints.
"""
from typing import Annotated, Optional

import structlog
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.database import get_db
from app.models import User, UserRole
from app.services.auth_service import AuthService
from sqlalchemy.ext.asyncio import AsyncSession

logger = structlog.get_logger(__name__)

security = HTTPBearer(auto_error=False)


async def get_current_user(
    credentials: Annotated[Optional[HTTPAuthorizationCredentials], Depends(security)],
    db: AsyncSession = Depends(get_db),
) -> User:
    """Extract and validate Bearer token, return authenticated User."""
    if not credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        auth_service = AuthService(db)
        user = await auth_service.get_current_user(credentials.credentials)
        return user
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(e),
            headers={"WWW-Authenticate": "Bearer"},
        )


async def get_current_active_user(
    user: Annotated[User, Depends(get_current_user)],
) -> User:
    """Require an active (non-disabled) user."""
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is disabled",
        )
    return user


def require_roles(*roles: UserRole):
    """
    Role-based access control factory.
    Usage: Depends(require_roles(UserRole.ADMIN, UserRole.SUPER_ADMIN))
    """
    async def role_checker(
        user: Annotated[User, Depends(get_current_active_user)],
    ) -> User:
        if user.role not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Insufficient permissions. Required roles: {[r.value for r in roles]}",
            )
        return user

    return role_checker


# Convenience shorthands
require_admin = require_roles(UserRole.ADMIN, UserRole.SUPER_ADMIN)
require_analyst = require_roles(UserRole.ANALYST, UserRole.ADMIN, UserRole.SUPER_ADMIN)

CurrentUser = Annotated[User, Depends(get_current_active_user)]
