from __future__ import annotations

import datetime as dt

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.security import (
    dummy_verify,
    hash_password,
    validate_password,
    verify_password,
)
from app.models import User
from app.utils.logger import get_logger

logger = get_logger("auth_service")


class AuthError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


def find_user_by_email(db: Session, email: str) -> User | None:
    return db.scalar(select(User).where(func.lower(User.email) == email.strip().lower()))


def register_user(db: Session, email: str, password: str, full_name: str | None, accept_terms: bool) -> User:
    if not accept_terms:
        raise AuthError("You must accept the terms and health-data notice to create an account.")
    email = email.strip().lower()
    validate_password(password, email)
    if find_user_by_email(db, email):
        # Generic message: do not confirm which emails are registered beyond what is unavoidable.
        raise AuthError("An account with this email may already exist. Try signing in.", 409)
    user = User(
        email=email,
        hashed_password=hash_password(password),
        full_name=full_name,
        role="user",
        consent_at=dt.datetime.now(dt.timezone.utc),
    )
    db.add(user)
    db.flush()
    return user


def authenticate(db: Session, email: str, password: str) -> User:
    user = find_user_by_email(db, email)
    if not user:
        dummy_verify()
        raise AuthError("Invalid email or password.", 401)
    if not verify_password(password, user.hashed_password):
        raise AuthError("Invalid email or password.", 401)
    if not user.is_active:
        raise AuthError("This account is disabled.", 403)
    user.last_login_at = dt.datetime.now(dt.timezone.utc)
    return user


def change_password(user: User, current: str, new: str) -> None:
    if not verify_password(current, user.hashed_password):
        raise AuthError("Current password is incorrect.", 400)
    validate_password(new, user.email)
    user.hashed_password = hash_password(new)
    user.token_version += 1  # revoke every existing session
