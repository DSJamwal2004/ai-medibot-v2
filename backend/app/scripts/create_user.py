"""Create or update a user with a given role (e.g. the first admin or a clinician).

Usage:
  python -m app.scripts.create_user --email admin@example.org --role admin
  (the password is read from the MEDIBOT_NEW_PASSWORD env var or prompted for; never pass it as an argument)
"""
from __future__ import annotations

import argparse
import getpass
import os

from sqlalchemy.orm import Session

from app.core.security import hash_password, validate_password
from app.models import User
from email_validator import EmailNotValidError, validate_email

from app.services.auth_service import find_user_by_email


def upsert_user(db: Session, email: str, password: str, role: str, only_if_missing: bool = False) -> User:
    try:
        email = validate_email(email, check_deliverability=False).normalized
    except EmailNotValidError as exc:
        raise ValueError(f"Invalid email: {exc}") from exc
    user = find_user_by_email(db, email)
    if user and only_if_missing:
        return user
    validate_password(password, email)
    if user is None:
        user = User(email=email.strip().lower(), hashed_password=hash_password(password), role=role)
        db.add(user)
    else:
        user.hashed_password = hash_password(password)
        user.role = role
        user.token_version += 1
    db.commit()
    return user


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--email", required=True)
    parser.add_argument("--role", choices=["user", "clinician", "admin"], default="user")
    args = parser.parse_args()
    password = os.environ.get("MEDIBOT_NEW_PASSWORD") or getpass.getpass("Password: ")

    from app.db.session import SessionLocal

    with SessionLocal() as db:
        user = upsert_user(db, args.email, password, args.role)
        print(f"OK: {user.email} (id={user.id}, role={user.role})")


if __name__ == "__main__":
    main()
