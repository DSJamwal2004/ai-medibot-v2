from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user
from app.core.ratelimit import limiter
from app.db.session import get_db
from app.models import User
from app.schemas.schemas import ChatRequest, ChatResponse, MessageOut
from app.services.assistant import handle_turn
from app.services.conversation_service import NotFound

router = APIRouter(tags=["chat"])


@router.post("/chat", response_model=ChatResponse)
def chat(payload: ChatRequest, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    limiter.check(f"chat:user:{user.id}", 20, 60)
    limiter.check(f"chat_day:user:{user.id}", 300, 86_400)
    try:
        turn = handle_turn(db, user, payload.message, payload.conversation_id)
    except NotFound:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return ChatResponse(
        conversation_id=turn.conversation.id,
        conversation_title=turn.conversation.title,
        user_message=MessageOut.model_validate(turn.user_message),
        message=MessageOut.model_validate(turn.assistant_message),
    )
