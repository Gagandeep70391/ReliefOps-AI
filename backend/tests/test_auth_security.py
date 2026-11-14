import jwt
import pytest
from app.core.config import settings
from app.core.authorization import build_role_guard
from app.core.security import (
    SecurityConfigurationError, create_access_token, decode_access_token,
    hash_password, verify_password,
)
from app.schemas.auth import UserCreate


def test_password_hash_is_salted_and_verifiable():
    first = hash_password("Correct Horse Battery 47")
    second = hash_password("Correct Horse Battery 47")
    assert first != second
    assert verify_password("Correct Horse Battery 47", first) is True
    assert verify_password("wrong password", first) is False


def test_password_policy_rejects_short_and_long_values():
    with pytest.raises(ValueError):
        hash_password("short")
    with pytest.raises(ValueError):
        hash_password("x" * 129)


def test_access_token_contains_subject_and_version(monkeypatch):
    monkeypatch.setattr(settings, "auth_secret_key", "test-secret-key-that-is-long-enough-123456")
    token, expires_in = create_access_token(17, token_version=3)
    claims = decode_access_token(token)
    assert claims["sub"] == "17"
    assert claims["ver"] == 3
    assert claims["token_type"] == "access"
    assert expires_in == settings.auth_access_token_expire_minutes * 60


def test_access_token_rejects_modified_signature(monkeypatch):
    monkeypatch.setattr(settings, "auth_secret_key", "test-secret-key-that-is-long-enough-123456")
    token, _ = create_access_token(17, token_version=0)
    modified = token[:-1] + ("a" if token[-1] != "a" else "b")
    with pytest.raises(jwt.InvalidTokenError):
        decode_access_token(modified)


def test_short_or_placeholder_jwt_secret_is_rejected(monkeypatch):
    monkeypatch.setattr(settings, "auth_secret_key", "REPLACE_WITH_A_RANDOM_SECRET_AT_LEAST_32_CHARACTERS")
    with pytest.raises(SecurityConfigurationError):
        create_access_token(1)


def test_user_creation_schema_normalizes_email_and_restricts_self_admin():
    payload = UserCreate(
        email="  COORDINATOR@EXAMPLE.ORG ",
        full_name="Test Coordinator",
        password="Correct Horse Battery 47",
        role="coordinator",
    )
    assert payload.email == "coordinator@example.org"
    with pytest.raises(Exception):
        UserCreate(
            email="admin@example.org",
            full_name="Self Signup Admin",
            password="Correct Horse Battery 47",
            role="admin",
        )


def test_role_guard_allows_coordinator_and_blocks_viewer():
    guard = build_role_guard(lambda: None, "admin", "coordinator")
    coordinator = type("User", (), {"role": "coordinator"})()
    assert guard(current_user=coordinator) is coordinator
    with pytest.raises(Exception) as exc:
        guard(current_user=type("User", (), {"role": "viewer"})())
    assert getattr(exc.value, "status_code", None) == 403
