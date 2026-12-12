"""ORM models. The schema is owned by Alembic migrations (backend/alembic/versions)."""
from __future__ import annotations

import datetime
from typing import Any, Optional

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Computed,
    DateTime,

    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.config import settings
from app.db.session import Base

ROLES = ("user", "clinician", "admin")
ESCALATION_STATUSES = ("requested", "in_review", "responded", "closed", "cancelled")
ESCALATION_URGENCIES = ("routine", "soon", "urgent")


def _now_col(**kw):
    return mapped_column(DateTime(timezone=True), server_default=func.now(), **kw)


class User(Base):
    __tablename__ = "users"
    __table_args__ = (CheckConstraint("role IN ('user','clinician','admin')", name="ck_users_role"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[Optional[str]] = mapped_column(String(120))
    role: Mapped[str] = mapped_column(String(20), nullable=False, server_default="user")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    token_version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    consent_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(timezone=True))
    last_login_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime.datetime] = _now_col()

    conversations: Mapped[list["Conversation"]] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )


class Conversation(Base):
    __tablename__ = "conversations"
    __table_args__ = (Index("ix_conversations_user_updated", "user_id", "updated_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    title: Mapped[Optional[str]] = mapped_column(String(200))
    # Rolling summary of messages older than the verbatim history window (conversation-scoped memory).
    summary: Mapped[Optional[str]] = mapped_column(Text)
    summary_upto_message_id: Mapped[Optional[int]] = mapped_column(Integer)
    created_at: Mapped[datetime.datetime] = _now_col()
    updated_at: Mapped[datetime.datetime] = _now_col(onupdate=func.now())

    user: Mapped[User] = relationship(back_populates="conversations")
    messages: Mapped[list["Message"]] = relationship(
        back_populates="conversation",
        order_by="Message.id",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (
        CheckConstraint("role IN ('user','assistant')", name="ck_messages_role"),
        Index("ix_messages_conversation_id_id", "conversation_id", "id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    conversation_id: Mapped[int] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    # Assistant metadata shown in the UI: sources, risk, grounded flag, mode, safety flags.
    meta: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON)
    created_at: Mapped[datetime.datetime] = _now_col()

    conversation: Mapped[Conversation] = relationship(back_populates="messages")


class DecisionLog(Base):
    """One row per assistant reply: how the answer was produced (for audit/debugging). No message text."""

    __tablename__ = "decision_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    message_id: Mapped[int] = mapped_column(
        ForeignKey("messages.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    conversation_id: Mapped[int] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    risk_level: Mapped[Optional[str]] = mapped_column(String(20))
    urgency: Mapped[Optional[str]] = mapped_column(String(30))
    should_escalate: Mapped[bool] = mapped_column(Boolean, server_default="false")
    red_flags_triggered: Mapped[Optional[list]] = mapped_column(JSON)
    citations: Mapped[Optional[list]] = mapped_column(JSON)
    llm_provider: Mapped[Optional[str]] = mapped_column(String(80))
    latency_ms: Mapped[Optional[int]] = mapped_column(Integer)
    mode: Mapped[Optional[str]] = mapped_column(String(30))  # generated | extractive | emergency | smalltalk
    grounded: Mapped[Optional[bool]] = mapped_column(Boolean)
    retrieval: Mapped[Optional[dict]] = mapped_column(JSON)  # query used, chunk ids + scores
    error: Mapped[Optional[str]] = mapped_column(String(300))
    created_at: Mapped[datetime.datetime] = _now_col()


class DocumentSource(Base):
    __tablename__ = "document_sources"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    external_id: Mapped[Optional[str]] = mapped_column(String(300), unique=True)
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    source_name: Mapped[str] = mapped_column(String(200), nullable=False)
    url: Mapped[Optional[str]] = mapped_column(String(1000))
    kind: Mapped[str] = mapped_column(String(30), nullable=False)  # medquad | upload
    license: Mapped[Optional[str]] = mapped_column(String(200))
    uploaded_by: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    chunk_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    created_at: Mapped[datetime.datetime] = _now_col()

    chunks: Mapped[list["DocumentChunk"]] = relationship(
        back_populates="source", cascade="all, delete-orphan", passive_deletes=True
    )


class DocumentChunk(Base):
    __tablename__ = "document_chunks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source_id: Mapped[int] = mapped_column(
        ForeignKey("document_sources.id", ondelete="CASCADE"), nullable=False, index=True
    )
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    heading: Mapped[Optional[str]] = mapped_column(String(500))
    content: Mapped[str] = mapped_column(Text, nullable=False)
    embedding: Mapped[list[float]] = mapped_column(Vector(settings.EMBEDDING_DIM), nullable=False)
    tsv: Mapped[Any] = mapped_column(
        TSVECTOR,
        Computed("to_tsvector('english', coalesce(heading,'') || ' ' || content)", persisted=True),
    )
    meta: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON)

    source: Mapped[DocumentSource] = relationship(back_populates="chunks")


class Escalation(Base):
    __tablename__ = "escalations"
    __table_args__ = (
        CheckConstraint(
            "status IN ('requested','in_review','responded','closed','cancelled')", name="ck_escalations_status"
        ),
        CheckConstraint("urgency IN ('routine','soon','urgent')", name="ck_escalations_urgency"),
        Index("ix_escalations_status_created", "status", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    conversation_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("conversations.id", ondelete="SET NULL"), index=True
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="requested")
    urgency: Mapped[str] = mapped_column(String(20), nullable=False, server_default="routine")
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    contact_preference: Mapped[Optional[str]] = mapped_column(String(200))
    # Copy of the recent conversation the user consented to share, so the request stays reviewable.
    context_snapshot: Mapped[Optional[list]] = mapped_column(JSON)
    assigned_to: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    clinician_response: Mapped[Optional[str]] = mapped_column(Text)
    notification_status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="not_configured")
    created_at: Mapped[datetime.datetime] = _now_col()
    updated_at: Mapped[datetime.datetime] = _now_col(onupdate=func.now())

    events: Mapped[list["EscalationEvent"]] = relationship(
        back_populates="escalation", order_by="EscalationEvent.id", cascade="all, delete-orphan", passive_deletes=True
    )


class EscalationEvent(Base):
    __tablename__ = "escalation_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    escalation_id: Mapped[int] = mapped_column(
        ForeignKey("escalations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    actor_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    actor_role: Mapped[Optional[str]] = mapped_column(String(20))
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    from_status: Mapped[Optional[str]] = mapped_column(String(20))
    to_status: Mapped[Optional[str]] = mapped_column(String(20))
    note: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime.datetime] = _now_col()

    escalation: Mapped[Escalation] = relationship(back_populates="events")


class AuditEvent(Base):
    __tablename__ = "audit_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    actor_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    action: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    resource_type: Mapped[Optional[str]] = mapped_column(String(40))
    resource_id: Mapped[Optional[str]] = mapped_column(String(60))
    ip_hash: Mapped[Optional[str]] = mapped_column(String(64))
    request_id: Mapped[Optional[str]] = mapped_column(String(40))
    details: Mapped[Optional[dict]] = mapped_column(JSON)
    created_at: Mapped[datetime.datetime] = _now_col(index=True)


__all__ = [
    "ROLES",
    "ESCALATION_STATUSES",
    "ESCALATION_URGENCIES",
    "User",
    "Conversation",
    "Message",
    "DecisionLog",
    "DocumentSource",
    "DocumentChunk",
    "Escalation",
    "EscalationEvent",
    "AuditEvent",
]
