from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user
from app.db.session import get_db
from app.models import User
from app.schemas.schemas import ConversationDetailOut, ConversationOut, RenameConversationRequest
from app.services import audit
from app.services import conversation_service as convs

router = APIRouter(prefix="/conversations", tags=["conversations"])


def _owned(db: Session, user: User, conversation_id: int, with_messages: bool = False):
    try:
        if with_messages:
            return convs.get_conversation_with_messages(db, user.id, conversation_id)
        return convs.get_owned_conversation(db, user.id, conversation_id)
    except convs.NotFound:
        raise HTTPException(status_code=404, detail="Conversation not found")


@router.get("", response_model=list[ConversationOut])
def list_conversations(
    q: Optional[str] = Query(default=None, max_length=100),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return convs.list_conversations(db, user.id, q=q)


@router.get("/{conversation_id}", response_model=ConversationDetailOut)
def get_conversation(conversation_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return _owned(db, user, conversation_id, with_messages=True)


@router.patch("/{conversation_id}", response_model=ConversationOut)
def rename_conversation(
    conversation_id: int,
    payload: RenameConversationRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    conv = _owned(db, user, conversation_id)
    conv.title = payload.title.strip()
    db.commit()
    db.refresh(conv)
    return conv


@router.delete("/{conversation_id}", status_code=204)
def delete_conversation(
    conversation_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    conv = _owned(db, user, conversation_id)
    db.delete(conv)
    audit.record(db, "conversation.deleted", actor_id=user.id, resource_type="conversation",
                 resource_id=conversation_id, request=request)
    db.commit()
    return Response(status_code=204)
