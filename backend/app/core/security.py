"""Password hashing (bcrypt) and session tokens (JWT, HS256)."""
from __future__ import annotations

import datetime as dt
import hashlib
import re
from typing import Optional

import bcrypt
import jwt

from app.core.config import settings

ALGORITHM = "HS256"
_BCRYPT_ROUNDS = 12


class PasswordPolicyError(ValueError):
    pass


def validate_password(password: str, email: Optional[str] = None) -> None:
    """Server-side password policy (NIST 800-63B style: length over composition rules)."""
    if len(password) < 10:
        raise PasswordPolicyError("Password must be at least 10 characters long.")
    if len(password.encode("utf-8")) > 72:
        raise PasswordPolicyError("Password must be at most 72 bytes.")
    if password.lower() in {"password123", "1234567890", "qwertyuiop", "medibot123"}:
        raise PasswordPolicyError("This password is too common.")
    if not re.search(r"[A-Za-z]", password) or not re.search(r"[^A-Za-z]", password):
        raise PasswordPolicyError("Use a mix of letters and numbers or symbols.")
    if email and email.split("@")[0].lower() in password.lower() and len(email.split("@")[0]) >= 4:
        raise PasswordPolicyError("Password must not contain your email name.")


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(_BCRYPT_ROUNDS)).decode()


def verify_password(plain: str, hashed: str) -> bool:
    try:
        # Legacy (v2.2) hashes were created from the first 72 chars; bcrypt itself only reads 72 bytes.
        return bcrypt.checkpw(plain.encode("utf-8")[:72], hashed.encode())
    except (ValueError, TypeError):
        return False


# A constant hash used to equalise timing when the user does not exist.
_DUMMY_HASH = bcrypt.hashpw(b"timing-equaliser", bcrypt.gensalt(_BCRYPT_ROUNDS)).decode()


def dummy_verify() -> None:
    verify_password("not-the-password", _DUMMY_HASH)


def create_access_token(user_id: int, token_version: int, role: str) -> str:
    now = dt.datetime.now(dt.timezone.utc)
    payload = {
        "sub": str(user_id),
        "ver": token_version,
        "role": role,
        "iat": now,
        "exp": now + dt.timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES),
        "iss": "medibot",
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=ALGORITHM)


def decode_access_token(token: str) -> Optional[dict]:
    try:
        return jwt.decode(
            token, settings.SECRET_KEY, algorithms=[ALGORITHM], issuer="medibot", options={"require": ["exp", "sub"]}
        )
    except jwt.PyJWTError:
        return None


def hash_ip(ip: Optional[str]) -> Optional[str]:
    """Pseudonymise IPs for audit logs (keyed hash; raw IPs are not stored)."""
    if not ip:
        return None
    return hashlib.sha256(f"{settings.SECRET_KEY}:{ip}".encode()).hexdigest()[:32]
