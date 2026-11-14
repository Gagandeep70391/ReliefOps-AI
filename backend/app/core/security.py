"""Password hashing and signed bearer-token helpers.

Passwords use PBKDF2-HMAC-SHA256 with a per-password random salt. Access tokens
are short-lived HS256 JWTs; authorization always reloads the user's current role
and active flag from the database rather than trusting token role claims.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt

from app.core.config import settings

PASSWORD_SCHEME = "pbkdf2_sha256"
PASSWORD_ITERATIONS = 600_000
PASSWORD_SALT_BYTES = 16
JWT_ALGORITHM = "HS256"
JWT_ISSUER = "reliefops-api"


class SecurityConfigurationError(RuntimeError):
    pass


def _secret_key() -> str:
    secret = (settings.auth_secret_key or "").strip()
    if len(secret.encode("utf-8")) < 32 or any(marker in secret.upper() for marker in ("REPLACE_WITH", "CHANGE_ME", "YOUR_SECRET")):
        raise SecurityConfigurationError(
            "AUTH_SECRET_KEY must be configured with at least 32 characters."
        )
    return secret


def hash_password(password: str) -> str:
    if not isinstance(password, str) or len(password) < 12 or len(password) > 128:
        raise ValueError("Password must contain between 12 and 128 characters")
    salt = secrets.token_bytes(PASSWORD_SALT_BYTES)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, PASSWORD_ITERATIONS
    )
    salt_text = base64.urlsafe_b64encode(salt).decode("ascii").rstrip("=")
    digest_text = base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")
    return f"{PASSWORD_SCHEME}${PASSWORD_ITERATIONS}${salt_text}${digest_text}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        scheme, iterations_text, salt_text, digest_text = stored_hash.split("$", 3)
        if scheme != PASSWORD_SCHEME:
            return False
        iterations = int(iterations_text)
        if iterations < 100_000 or iterations > 2_000_000:
            return False
        salt = base64.urlsafe_b64decode(salt_text + "=" * (-len(salt_text) % 4))
        expected = base64.urlsafe_b64decode(digest_text + "=" * (-len(digest_text) % 4))
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError, AttributeError):
        return False


def create_access_token(user_id: int, token_version: int = 0) -> tuple[str, int]:
    secret = _secret_key()
    expires_in = max(5, min(int(settings.auth_access_token_expire_minutes), 24 * 60)) * 60
    now = datetime.now(timezone.utc)
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "iss": JWT_ISSUER,
        "iat": now,
        "exp": now + timedelta(seconds=expires_in),
        "token_type": "access",
        "ver": int(token_version),
        "jti": secrets.token_urlsafe(12),
    }
    token = jwt.encode(payload, secret, algorithm=JWT_ALGORITHM)
    return token, expires_in


def decode_access_token(token: str) -> dict[str, Any]:
    return jwt.decode(
        token,
        _secret_key(),
        algorithms=[JWT_ALGORITHM],
        issuer=JWT_ISSUER,
        options={"require": ["sub", "exp", "iat", "iss", "token_type"]},
    )
