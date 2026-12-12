from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.dependencies import get_current_user
from app.core.ratelimit import limit_by_ip, limiter
from app.core.security import PasswordPolicyError, create_access_token, verify_password
from app.db.session import get_db
from app.models import User
from app.schemas.schemas import (
    ChangePasswordRequest,
    DeleteAccountRequest,
    LoginRequest,
    RegisterRequest,
    SessionOut,
    UpdateProfileRequest,
    UserOut,
)
from app.services import audit
from app.services.auth_service import AuthError, authenticate, change_password, register_user

router = APIRouter(prefix="/auth", tags=["auth"])


def _issue_session(response: Response, user: User) -> SessionOut:
    token = create_access_token(user.id, user.token_version, user.role)
    max_age = settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60
    response.set_cookie(
        settings.COOKIE_NAME,
        token,
        max_age=max_age,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        domain=settings.COOKIE_DOMAIN,
        path="/",
    )
    return SessionOut(user=UserOut.model_validate(user), access_token=token, expires_in=max_age)


def _clear_cookie(response: Response) -> None:
    response.delete_cookie(settings.COOKIE_NAME, domain=settings.COOKIE_DOMAIN, path="/")


@router.post(
    "/register",
    response_model=SessionOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(limit_by_ip("register", 10, 3600))],
)
def register(payload: RegisterRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    try:
        user = register_user(db, payload.email, payload.password, payload.full_name, payload.accept_terms)
    except PasswordPolicyError as e:
        raise HTTPException(status_code=422, detail=str(e))
    except AuthError as e:
        raise HTTPException(status_code=e.status_code, detail=str(e))
    audit.record(db, "user.register", actor_id=user.id, resource_type="user", resource_id=user.id, request=request)
    db.commit()
    return _issue_session(response, user)


@router.post("/login", response_model=SessionOut, dependencies=[Depends(limit_by_ip("login", 20, 300))])
def login(payload: LoginRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    limiter.check(f"login:email:{payload.email.lower()}", 8, 300)
    try:
        user = authenticate(db, payload.email, payload.password)
    except AuthError as e:
        audit.record(db, "auth.login_failed", request=request, details={"reason": str(e)}, commit=True)
        raise HTTPException(status_code=e.status_code, detail=str(e))
    audit.record(db, "auth.login", actor_id=user.id, resource_type="user", resource_id=user.id, request=request)
    db.commit()
    return _issue_session(response, user)


@router.post("/logout", status_code=204)
def logout(response: Response):
    _clear_cookie(response)
    response.status_code = 204
    return response


@router.post("/logout-all", status_code=204)
def logout_all(
    request: Request, response: Response, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    user.token_version += 1
    audit.record(db, "auth.logout_all", actor_id=user.id, resource_type="user", resource_id=user.id, request=request)
    db.commit()
    _clear_cookie(response)
    response.status_code = 204
    return response


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return user


@router.patch("/me", response_model=UserOut)
def update_me(payload: UpdateProfileRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    user.full_name = (payload.full_name or "").strip() or None
    db.commit()
    return user


@router.post("/change-password", response_model=SessionOut, dependencies=[Depends(limit_by_ip("pwchange", 10, 3600))])
def change_pw(
    payload: ChangePasswordRequest,
    request: Request,
    response: Response,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        change_password(user, payload.current_password, payload.new_password)
    except PasswordPolicyError as e:
        raise HTTPException(status_code=422, detail=str(e))
    except AuthError as e:
        raise HTTPException(status_code=e.status_code, detail=str(e))
    audit.record(db, "user.password_changed", actor_id=user.id, resource_type="user", resource_id=user.id, request=request)
    db.commit()
    return _issue_session(response, user)  # new session for this device; all others are revoked


@router.delete("/me", status_code=204, dependencies=[Depends(limit_by_ip("delete_account", 5, 3600))])
def delete_account(
    payload: DeleteAccountRequest,
    request: Request,
    response: Response,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Permanently deletes the account and all of its conversations, messages and escalation requests."""
    if not verify_password(payload.password, user.hashed_password):
        raise HTTPException(status_code=400, detail="Password is incorrect.")
    uid = user.id
    db.delete(user)
    audit.record(db, "user.deleted", resource_type="user", resource_id=uid, request=request)
    db.commit()
    _clear_cookie(response)
    response.status_code = 204
    return response
