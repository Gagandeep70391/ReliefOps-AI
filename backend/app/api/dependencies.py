"""Authentication and role-based dependencies for protected API routes."""
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.authorization import build_role_guard
from app.core.security import SecurityConfigurationError, decode_access_token
from app.db.session import get_db
from app.models.user import User

oauth2_scheme = OAuth2PasswordBearer(
    tokenUrl=f"{settings.api_v1_prefix}/auth/login",
    auto_error=False,
)


def get_current_user(
    token: str | None = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> User:
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentication required. Sign in to obtain an access token.",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if not token:
        raise unauthorized
    try:
        payload = decode_access_token(token)
        if payload.get("token_type") != "access":
            raise unauthorized
        user_id = int(payload.get("sub", ""))
    except (jwt.InvalidTokenError, ValueError, TypeError, SecurityConfigurationError):
        raise unauthorized from None

    user = db.get(User, user_id)
    if user is None or not user.is_active or int(payload.get("ver", -1)) != user.token_version:
        raise unauthorized
    return user


def require_roles(*allowed_roles: str):
    """Return a dependency that rejects authenticated users outside allowed_roles."""
    return build_role_guard(get_current_user, *allowed_roles)
