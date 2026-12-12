"""Conversation persistence and conversation-scoped memory. Every query is scoped by user_id."""
from __future__ import annotations

from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.config import settings
from app.models import Conversation, Message
from app.services.llm import LLMClient, LLMError
from app.services.prompts import SUMMARY_SYSTEM
from app.utils.logger import get_logger

logger = get_logger("conversations")


class NotFound(Exception):
    pass


def get_owned_conversation(db: Session, user_id: int, conversation_id: int) -> Conversation:
    conv = db.scalar(select(Conversation).where(Conversation.id == conversation_id, Conversation.user_id == user_id))
    if conv is None:
        raise NotFound()
    return conv


def get_conversation_with_messages(db: Session, user_id: int, conversation_id: int) -> Conversation:
    conv = db.scalar(
        select(Conversation)
        .where(Conversation.id == conversation_id, Conversation.user_id == user_id)
        .options(selectinload(Conversation.messages))
    )
    if conv is None:
        raise NotFound()
    return conv


def list_conversations(db: Session, user_id: int, limit: int = 100, q: Optional[str] = None) -> list[Conversation]:
    stmt = select(Conversation).where(Conversation.user_id == user_id)
    if q:
        stmt = stmt.where(Conversation.title.ilike(f"%{q.replace('%', '').replace('_', '')}%"))
    return list(db.scalars(stmt.order_by(Conversation.updated_at.desc(), Conversation.id.desc()).limit(limit)))


def create_conversation(db: Session, user_id: int) -> Conversation:
    conv = Conversation(user_id=user_id)
    db.add(conv)
    db.flush()
    return conv


def make_title(text: str) -> str:
    words = text.strip().split()
    title = " ".join(words[:8])
    if len(title) > 60:
        title = title[:57].rstrip() + "…"
    return (title[:1].upper() + title[1:]) if title else "New conversation"


def add_message(db: Session, conv: Conversation, role: str, content: str, meta: Optional[dict] = None) -> Message:
    msg = Message(conversation_id=conv.id, user_id=conv.user_id, role=role, content=content, meta=meta)
    db.add(msg)
    conv.updated_at = func.now()
    db.flush()
    return msg


def recent_history(db: Session, conv: Conversation, before_message_id: int) -> list[dict]:
    """Latest messages of THIS conversation before the current one, oldest first, within a char budget."""
    rows = list(
        db.scalars(
            select(Message)
            .where(Message.conversation_id == conv.id, Message.id < before_message_id)
            .order_by(Message.id.desc())
            .limit(settings.HISTORY_MAX_MESSAGES)
        )
    )
    history: list[dict] = []
    budget = settings.HISTORY_MAX_CHARS
    for m in rows:  # newest first
        content = m.content if len(m.content) <= 1500 else m.content[:1500] + " …"
        if budget - len(content) < 0:
            break
        budget -= len(content)
        history.append({"role": m.role, "content": content, "id": m.id})
    history.reverse()
    # Providers require the first turn to be from the user.
    while history and history[0]["role"] != "user":
        history.pop(0)
    return history


def maybe_update_summary(db: Session, conv: Conversation, llm: Optional[LLMClient]) -> None:
    """Fold messages that have dropped out of the verbatim window into a rolling summary."""
    if llm is None:
        return
    window_ids = list(
        db.scalars(
            select(Message.id)
            .where(Message.conversation_id == conv.id)
            .order_by(Message.id.desc())
            .limit(settings.HISTORY_MAX_MESSAGES)
        )
    )
    if len(window_ids) < settings.HISTORY_MAX_MESSAGES:
        return
    oldest_in_window = min(window_ids)
    already = conv.summary_upto_message_id or 0
    pending = list(
        db.scalars(
            select(Message)
            .where(Message.conversation_id == conv.id, Message.id > already, Message.id < oldest_in_window)
            .order_by(Message.id)
        )
    )
    if len(pending) < 4:  # batch to limit LLM calls
        return
    transcript = "\n".join(f"{m.role.upper()}: {m.content[:800]}" for m in pending)
    prior = f"Existing summary:\n{conv.summary}\n\n" if conv.summary else ""
    try:
        summary = llm.complete(
            SUMMARY_SYSTEM, [{"role": "user", "content": f"{prior}New messages:\n{transcript}"}], max_tokens=250,
            timeout=settings.LLM_HELPER_TIMEOUT_SECONDS,
        ).strip()
    except LLMError as e:
        logger.warning("summary_failed", conversation_id=conv.id, error=str(e))
        return
    if summary:
        conv.summary = summary[:2000]
        conv.summary_upto_message_id = pending[-1].id
