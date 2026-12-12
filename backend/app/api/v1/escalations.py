from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user, require_roles
from app.core.ratelimit import limiter
from app.db.session import get_db
from app.models import Escalation, User
from app.schemas.schemas import (
    EscalationCreate,
    EscalationEventOut,
    EscalationOut,
    EscalationReviewOut,
    EscalationStatus,
    EscalationUpdate,
)
from app.services import audit
from app.services import escalation_service as svc

router = APIRouter(tags=["escalations"])


def _user_view(esc: Escalation) -> EscalationOut:
    out = EscalationOut.model_validate(esc)
    # Internal clinician notes are not shown to the requesting user.
    out.events = [EscalationEventOut.model_validate(e).model_copy(update={"note": None}) for e in esc.events]
    return out


def _review_view(db: Session, esc: Escalation) -> EscalationReviewOut:
    owner = db.get(User, esc.user_id)
    assignee = db.get(User, esc.assigned_to) if esc.assigned_to else None
    base = EscalationOut.model_validate(esc).model_dump()
    return EscalationReviewOut(
        **base,
        user_email=owner.email if owner else "(deleted)",
        user_name=owner.full_name if owner else None,
        assigned_to_email=assignee.email if assignee else None,
        context_snapshot=esc.context_snapshot,
    )


def _raise(e: svc.EscalationError):
    raise HTTPException(status_code=e.status_code, detail=str(e))


# ── Requesting user ──────────────────────────────────────────────────────────


@router.post("/escalations", response_model=EscalationOut, status_code=201)
def create_escalation(
    payload: EscalationCreate, request: Request, db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    limiter.check(f"escalate:user:{user.id}", 5, 3600)
    try:
        esc = svc.create(db, user, payload.conversation_id, payload.reason, payload.urgency,
                         payload.contact_preference, payload.consent_to_share)
    except svc.EscalationError as e:
        _raise(e)
    audit.record(db, "escalation.created", actor_id=user.id, resource_type="escalation", resource_id=esc.id,
                 request=request, details={"urgency": esc.urgency, "notification": esc.notification_status})
    db.commit()
    db.refresh(esc)
    return _user_view(esc)


@router.get("/escalations", response_model=list[EscalationOut])
def my_escalations(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return [_user_view(e) for e in svc.list_for_user(db, user)]


@router.get("/escalations/{escalation_id}", response_model=EscalationOut)
def my_escalation(escalation_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    try:
        return _user_view(svc.get_for_user(db, user, escalation_id))
    except svc.EscalationError as e:
        _raise(e)


@router.post("/escalations/{escalation_id}/cancel", response_model=EscalationOut)
def cancel_escalation(
    escalation_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    try:
        esc = svc.cancel(db, user, escalation_id)
    except svc.EscalationError as e:
        _raise(e)
    audit.record(db, "escalation.cancelled", actor_id=user.id, resource_type="escalation", resource_id=esc.id,
                 request=request)
    db.commit()
    db.refresh(esc)
    return _user_view(esc)


# ── Clinicians / admins ──────────────────────────────────────────────────────

reviewer = require_roles("clinician", "admin")


@router.get("/clinician/escalations", response_model=list[EscalationReviewOut])
def review_queue(
    status: Optional[EscalationStatus] = Query(default=None),
    db: Session = Depends(get_db),
    actor: User = Depends(reviewer),
):
    return [_review_view(db, e) for e in svc.list_queue(db, status)]


@router.get("/clinician/escalations/{escalation_id}", response_model=EscalationReviewOut)
def review_detail(escalation_id: int, request: Request, db: Session = Depends(get_db), actor: User = Depends(reviewer)):
    try:
        esc = svc.get_any(db, escalation_id)
    except svc.EscalationError as e:
        _raise(e)
    audit.record(db, "escalation.viewed", actor_id=actor.id, resource_type="escalation", resource_id=esc.id,
                 request=request, commit=True)
    return _review_view(db, esc)


@router.patch("/clinician/escalations/{escalation_id}", response_model=EscalationReviewOut)
def review_update(
    escalation_id: int,
    payload: EscalationUpdate,
    request: Request,
    db: Session = Depends(get_db),
    actor: User = Depends(reviewer),
):
    try:
        esc = svc.get_any(db, escalation_id)
        before = esc.status
        svc.review_update(db, actor, esc, payload.status, payload.note, payload.clinician_response, payload.assign_to_me)
    except svc.EscalationError as e:
        db.rollback()
        _raise(e)
    audit.record(db, "escalation.updated", actor_id=actor.id, resource_type="escalation", resource_id=esc.id,
                 request=request, details={"from": before, "to": esc.status})
    db.commit()
    db.refresh(esc)
    return _review_view(db, esc)
