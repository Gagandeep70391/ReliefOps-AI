from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.models.user import User
from app.services.auth_service import (
    authenticate_user, change_password, create_user, set_user_active,
)


def make_db():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return engine, Session(engine)


def test_user_creation_and_email_login_are_case_insensitive():
    engine, db = make_db()
    user = create_user(
        db,
        email="Coordinator@Example.org",
        full_name="Test Coordinator",
        password="Correct Horse Battery 47",
        role="coordinator",
    )
    authenticated = authenticate_user(
        db, email="COORDINATOR@example.org", password="Correct Horse Battery 47"
    )
    assert user.email == "coordinator@example.org"
    assert authenticated is not None
    assert authenticated.id == user.id
    assert authenticated.last_login_at is not None
    db.close()
    engine.dispose()


def test_inactive_user_cannot_authenticate():
    engine, db = make_db()
    user = create_user(
        db,
        email="viewer@example.org",
        full_name="Test Viewer",
        password="Correct Horse Battery 47",
        role="viewer",
    )
    initial_version = user.token_version
    set_user_active(db, user, is_active=False)
    assert user.token_version == initial_version + 1
    assert authenticate_user(
        db, email="viewer@example.org", password="Correct Horse Battery 47"
    ) is None
    db.close()
    engine.dispose()


def test_last_active_admin_cannot_be_deactivated():
    engine, db = make_db()
    admin = create_user(
        db,
        email="admin@example.org",
        full_name="Test Admin",
        password="Correct Horse Battery 47",
        role="admin",
    )
    try:
        set_user_active(db, admin, is_active=False)
    except ValueError as exc:
        assert "last active administrator" in str(exc)
    else:
        raise AssertionError("The last active administrator must not be deactivated")
    assert db.get(User, admin.id).is_active is True
    db.close()
    engine.dispose()


def test_password_change_increments_token_version_and_replaces_password():
    engine, db = make_db()
    user = create_user(
        db,
        email="coordinator@example.org",
        full_name="Test Coordinator",
        password="Correct Horse Battery 47",
        role="coordinator",
    )
    original_version = user.token_version
    change_password(
        db,
        user,
        current_password="Correct Horse Battery 47",
        new_password="Another Correct Horse 58",
    )
    assert user.token_version == original_version + 1
    assert authenticate_user(
        db, email=user.email, password="Correct Horse Battery 47"
    ) is None
    assert authenticate_user(
        db, email=user.email, password="Another Correct Horse 58"
    ) is not None
    db.close()
    engine.dispose()
