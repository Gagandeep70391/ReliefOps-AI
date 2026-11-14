"""Reusable role guard factory, kept independent of database wiring for testing."""
from collections.abc import Callable

from fastapi import Depends, HTTPException


def build_role_guard(user_dependency: Callable, *allowed_roles: str) -> Callable:
    normalized = {role.strip().lower() for role in allowed_roles}

    def role_checker(current_user=Depends(user_dependency)):
        if getattr(current_user, "role", None) not in normalized:
            raise HTTPException(
                status_code=403,
                detail="Your account does not have permission to perform this action.",
            )
        return current_user

    return role_checker
