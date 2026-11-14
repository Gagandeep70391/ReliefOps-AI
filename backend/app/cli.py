"""Local administrative commands. Create the first admin without a public signup route."""
import getpass
import sys

from sqlalchemy import select

from app.core.config import settings
from app.core.security import SecurityConfigurationError
from app.db.base import Base
from app.db.session import SessionLocal, engine
from app import models as _models  # noqa: F401 - register model metadata
from app.models.user import User
from app.services.auth_service import create_user


def create_first_admin() -> int:
    secret = (settings.auth_secret_key or "").strip()
    if len(secret.encode("utf-8")) < 32 or any(marker in secret.upper() for marker in ("REPLACE_WITH", "CHANGE_ME", "YOUR_SECRET")):
        print("ERROR: Set AUTH_SECRET_KEY to a random value of at least 32 characters in backend/.env first.")
        return 2
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        existing_admin = db.scalar(select(User).where(User.role == "admin").limit(1))
        if existing_admin is not None:
            print("An administrator already exists. Use the authenticated admin API to manage users.")
            return 2
        email = input("Administrator email: ").strip().lower()
        full_name = input("Administrator full name: ").strip()
        password = getpass.getpass("Administrator password (minimum 12 characters): ")
        confirmation = getpass.getpass("Confirm password: ")
        if password != confirmation:
            print("ERROR: Passwords do not match.")
            return 2
        try:
            user = create_user(
                db, email=email, full_name=full_name, password=password, role="admin"
            )
        except (ValueError, SecurityConfigurationError) as exc:
            print(f"ERROR: {exc}")
            return 2
        print(f"Created administrator account for {user.email} (user ID {user.id}).")
        print("Sign in through POST /api/v1/auth/login. The password is not displayed or stored in plaintext.")
        return 0
    finally:
        db.close()


def main() -> int:
    if len(sys.argv) != 2 or sys.argv[1] != "create-admin":
        print("Usage: python -m app.cli create-admin")
        return 2
    return create_first_admin()


if __name__ == "__main__":
    raise SystemExit(main())
