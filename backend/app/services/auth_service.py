"""Database operations for user provisioning and authentication."""
from datetime import datetime, timezone
import re

from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from app.core.security import hash_password, verify_password
from app.models.user import User

VALID_ROLES = {"admin", "coordinator", "viewer"}


def normalize_email(email: str) -> str:
    return email.strip().lower()


def get_user_by_email(db: Session, email: str) -> User | None:
    return db.scalar(select(User).where(User.email == normalize_email(email)))


def create_user(
    db: Session,
    *,
    email: str,
    full_name: str,
    password: str,
    role: str,
) -> User:
    normalized_email = normalize_email(email)
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", normalized_email):
        raise ValueError("A valid email address is required")
    if len(full_name.strip()) < 2 or len(full_name.strip()) > 120:
        raise ValueError("Full name must contain between 2 and 120 characters")
    normalized_role = role.strip().lower()
    if normalized_role not in VALID_ROLES:
        raise ValueError("Unsupported user role")
    if get_user_by_email(db, normalized_email) is not None:
        raise ValueError("A user with this email already exists")
    user = User(
        email=normalized_email,
        full_name=full_name.strip(),
        password_hash=hash_password(password),
        role=normalized_role,
        is_active=True,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ValueError("A user with this email already exists") from exc
    db.refresh(user)
    return user


def authenticate_user(db: Session, *, email: str, password: str) -> User | None:
    user = get_user_by_email(db, email)
    if user is None or not user.is_active or not verify_password(password, user.password_hash):
        return None
    user.last_login_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(user)
    return user


def list_users(db: Session, *, limit: int = 200) -> list[User]:
    return list(db.scalars(select(User).order_by(User.created_at.desc()).limit(limit)).all())


def set_user_active(db: Session, user: User, *, is_active: bool) -> User:
    if user.is_active == is_active:
        return user
    if not is_active and user.role == "admin":
        # Lock active admin rows so two concurrent deactivation requests cannot
        # both observe a count of two and accidentally leave no active admin.
        active_admins = list(db.scalars(
            select(User)
            .where(User.role == "admin", User.is_active.is_(True))
            .with_for_update()
        ).all())
        if len(active_admins) <= 1:
            raise ValueError("The last active administrator cannot be deactivated")
    user.is_active = is_active
    user.token_version += 1
    db.commit()
    db.refresh(user)
    return user


def change_password(db: Session, user: User, *, current_password: str, new_password: str) -> None:
    if not verify_password(current_password, user.password_hash):
        raise ValueError("Current password is incorrect")
    user.password_hash = hash_password(new_password)
    user.token_version += 1
    db.commit()
