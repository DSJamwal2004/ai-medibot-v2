"""Authentication / authorisation dependencies.

A request is authenticated by either:
  * the httpOnly session cookie (browser) — unsafe methods must also send `X-Requested-With`
    (custom headers cannot be sent cross-site without passing CORS, which blocks CSRF), or
  * an `Authorization: Bearer <jwt>` header (API clients, tests).
"""
from __future__ import annotations

from typing import Callable, Optional

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import decode_access_token
from app.db.session import get_db
from app.models import User

_SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def _unauthorized(detail: str = "Not authenticated") -> HTTPException:
    return HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=detail)


def _extract_token(request: Request) -> Optional[str]:
    auth = request.headers.get("authorization")
    if auth and auth.lower().startswith("bearer "):
        return auth[7:].strip()
    token = request.cookies.get(settings.COOKIE_NAME)
    if token:
        if request.method not in _SAFE_METHODS and request.headers.get("x-requested-with") != "medibot":
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Missing CSRF header")
        return token
    return None


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    token = _extract_token(request)
    if not token:
        raise _unauthorized()
    payload = decode_access_token(token)
    if not payload:
        raise _unauthorized("Session expired or invalid")
    try:
        user_id = int(payload["sub"])
    except (KeyError, ValueError):
        raise _unauthorized("Session expired or invalid")
    user = db.get(User, user_id)
    if not user or not user.is_active or payload.get("ver") != user.token_version:
        raise _unauthorized("Session expired or invalid")
    request.state.user_id = user.id
    return user


def require_roles(*roles: str) -> Callable[..., User]:
    def dependency(user: User = Depends(get_current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions")
        return user

    return dependency
