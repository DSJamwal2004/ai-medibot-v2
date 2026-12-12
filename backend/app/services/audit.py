"""Audit trail. Records who did what to which resource — never message content or credentials."""
from __future__ import annotations

from typing import Any, Optional

from fastapi import Request
from sqlalchemy.orm import Session

from app.core.request_context import client_ip, request_id_var
from app.core.security import hash_ip
from app.models import AuditEvent
from app.utils.logger import get_logger

logger = get_logger("audit")


def record(
    db: Session,
    action: str,
    *,
    actor_id: Optional[int] = None,
    resource_type: Optional[str] = None,
    resource_id: Any = None,
    request: Optional[Request] = None,
    details: Optional[dict] = None,
    commit: bool = False,
) -> None:
    event = AuditEvent(
        actor_id=actor_id,
        action=action,
        resource_type=resource_type,
        resource_id=str(resource_id) if resource_id is not None else None,
        ip_hash=hash_ip(client_ip(request)) if request is not None else None,
        request_id=request_id_var.get(),
        details=details,
    )
    db.add(event)
    if commit:
        db.commit()
    logger.info("audit", action=action, actor_id=actor_id, resource_type=resource_type, resource_id=resource_id)
