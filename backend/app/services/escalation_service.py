"""Clinician-review (escalation) workflow.

Truthfulness rules: `notification_status` is "sent" only when the configured webhook accepted the
notification; otherwise the request is simply queued for clinicians who use the review console.
The webhook payload contains no health information (only id, urgency and a link).
"""
from __future__ import annotations

from typing import Optional

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.config import settings
from app.models import Conversation, Escalation, EscalationEvent, Message, User
from app.utils.logger import get_logger

logger = get_logger("escalations")

ACTIVE = ("requested", "in_review")
TRANSITIONS: dict[str, set[str]] = {
    "requested": {"in_review", "responded", "closed"},
    "in_review": {"responded", "closed"},
    "responded": {"in_review", "closed"},
    "closed": set(),
    "cancelled": set(),
}


class EscalationError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


def _snapshot(db: Session, conv: Conversation, limit: int = 20) -> list[dict]:
    msgs = list(
        db.scalars(select(Message).where(Message.conversation_id == conv.id).order_by(Message.id.desc()).limit(limit))
    )
    msgs.reverse()
    return [
        {
            "role": m.role,
            "content": m.content,
            "created_at": m.created_at.isoformat() if m.created_at else None,
            "risk_level": (m.meta or {}).get("risk_level"),
            "red_flags": (m.meta or {}).get("red_flags"),
        }
        for m in msgs
    ]


def _notify(escalation: Escalation) -> str:
    url = settings.ESCALATION_WEBHOOK_URL
    if not url:
        return "not_configured"
    link = f"{settings.PUBLIC_APP_URL.rstrip('/')}/clinician" if settings.PUBLIC_APP_URL else "the clinician console"
    text = f"New MediBot clinician-review request #{escalation.id} (urgency: {escalation.urgency}). Review it in {link}."
    try:
        r = httpx.post(url, json={"text": text, "content": text}, timeout=8)
        if r.status_code < 300:
            return "sent"
        logger.warning("escalation_webhook_rejected", status=r.status_code)
    except httpx.HTTPError as e:
        logger.warning("escalation_webhook_failed", error=type(e).__name__)
    return "failed"


def create(
    db: Session, user: User, conversation_id: int, reason: str, urgency: str, contact: Optional[str], consent: bool
) -> Escalation:
    if not consent:
        raise EscalationError("Consent to share this conversation with clinicians is required.", 422)
    conv = db.scalar(select(Conversation).where(Conversation.id == conversation_id, Conversation.user_id == user.id))
    if conv is None:
        raise EscalationError("Conversation not found", 404)
    existing = db.scalar(
        select(Escalation).where(Escalation.conversation_id == conv.id, Escalation.status.in_(ACTIVE))
    )
    if existing:
        raise EscalationError("This conversation already has an open clinician-review request.", 409)
    esc = Escalation(
        user_id=user.id,
        conversation_id=conv.id,
        reason=reason.strip(),
        urgency=urgency,
        contact_preference=(contact or "").strip() or None,
        context_snapshot=_snapshot(db, conv),
        status="requested",
    )
    db.add(esc)
    db.flush()
    db.add(EscalationEvent(escalation_id=esc.id, actor_id=user.id, actor_role=user.role, event_type="created",
                           to_status="requested"))
    esc.notification_status = _notify(esc)
    db.add(EscalationEvent(escalation_id=esc.id, actor_role="system", event_type=f"notification_{esc.notification_status}"))
    return esc


def get_for_user(db: Session, user: User, escalation_id: int) -> Escalation:
    esc = db.scalar(
        select(Escalation)
        .where(Escalation.id == escalation_id, Escalation.user_id == user.id)
        .options(selectinload(Escalation.events))
    )
    if esc is None:
        raise EscalationError("Escalation not found", 404)
    return esc


def list_for_user(db: Session, user: User) -> list[Escalation]:
    return list(
        db.scalars(
            select(Escalation).where(Escalation.user_id == user.id)
            .options(selectinload(Escalation.events)).order_by(Escalation.id.desc())
        )
    )


def cancel(db: Session, user: User, escalation_id: int) -> Escalation:
    esc = get_for_user(db, user, escalation_id)
    if esc.status not in ACTIVE:
        raise EscalationError("Only open requests can be cancelled.", 409)
    db.add(EscalationEvent(escalation_id=esc.id, actor_id=user.id, actor_role=user.role, event_type="cancelled",
                           from_status=esc.status, to_status="cancelled"))
    esc.status = "cancelled"
    return esc


def list_queue(db: Session, status: Optional[str]) -> list[Escalation]:
    stmt = select(Escalation).options(selectinload(Escalation.events))
    if status:
        stmt = stmt.where(Escalation.status == status)
    urgency_order = {"urgent": 0, "soon": 1, "routine": 2}
    items = list(db.scalars(stmt.order_by(Escalation.created_at.desc()).limit(200)))
    return sorted(items, key=lambda e: (e.status not in ACTIVE, urgency_order.get(e.urgency, 3)))


def get_any(db: Session, escalation_id: int) -> Escalation:
    esc = db.scalar(select(Escalation).where(Escalation.id == escalation_id).options(selectinload(Escalation.events)))
    if esc is None:
        raise EscalationError("Escalation not found", 404)
    return esc


def review_update(
    db: Session, actor: User, esc: Escalation, status: Optional[str], note: Optional[str],
    response: Optional[str], assign_to_me: bool,
) -> Escalation:
    if assign_to_me and esc.assigned_to != actor.id:
        esc.assigned_to = actor.id
        db.add(EscalationEvent(escalation_id=esc.id, actor_id=actor.id, actor_role=actor.role, event_type="assigned"))
    if response is not None and response.strip():
        esc.clinician_response = response.strip()
        db.add(EscalationEvent(escalation_id=esc.id, actor_id=actor.id, actor_role=actor.role,
                               event_type="response_added"))
        if status is None and esc.status in ACTIVE:
            status = "responded"
    if status and status != esc.status:
        if status not in TRANSITIONS.get(esc.status, set()):
            raise EscalationError(f"Cannot change status from {esc.status} to {status}.", 409)
        if status == "responded" and not (esc.clinician_response or "").strip():
            raise EscalationError("Add a response for the user before marking the request as responded.", 422)
        db.add(EscalationEvent(escalation_id=esc.id, actor_id=actor.id, actor_role=actor.role,
                               event_type="status_changed", from_status=esc.status, to_status=status, note=note))
        esc.status = status
    elif note and note.strip():
        db.add(EscalationEvent(escalation_id=esc.id, actor_id=actor.id, actor_role=actor.role, event_type="note",
                               note=note.strip()))
    return esc
