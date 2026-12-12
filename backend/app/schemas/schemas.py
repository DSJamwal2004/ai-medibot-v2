"""HTTP request/response contracts."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.core.config import settings

Role = Literal["user", "clinician", "admin"]
RiskLevel = Literal["low", "medium", "high"]
Urgency = Literal["none", "consult_doctor", "emergency"]
EscalationStatus = Literal["requested", "in_review", "responded", "closed", "cancelled"]
EscalationUrgency = Literal["routine", "soon", "urgent"]


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ── Auth / users ─────────────────────────────────────────────────────────────


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=200)
    full_name: Optional[str] = Field(default=None, max_length=120)
    accept_terms: bool = Field(description="User accepted the terms and the health-data notice")

    @field_validator("full_name")
    @classmethod
    def _strip(cls, v):
        return v.strip() or None if v else None


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=200)


class UserOut(ORM):
    id: int
    email: str
    full_name: Optional[str]
    role: Role
    created_at: datetime


class SessionOut(BaseModel):
    user: UserOut
    access_token: str = Field(description="Also set as an httpOnly cookie; returned for non-browser API clients")
    token_type: str = "bearer"
    expires_in: int


class UpdateProfileRequest(BaseModel):
    full_name: Optional[str] = Field(default=None, max_length=120)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=200)
    new_password: str = Field(min_length=1, max_length=200)


class DeleteAccountRequest(BaseModel):
    password: str = Field(min_length=1, max_length=200)


# ── Chat ─────────────────────────────────────────────────────────────────────


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=settings.MAX_MESSAGE_CHARS)
    conversation_id: Optional[int] = None

    @field_validator("message")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Message cannot be empty")
        return v.strip()


class SourceOut(BaseModel):
    number: int
    chunk_id: int
    source_id: int
    title: str
    source_name: str
    url: Optional[str] = None
    excerpt: str
    similarity: float
    cited: bool


class AssistantMeta(BaseModel):
    mode: Literal["generated", "extractive", "emergency", "smalltalk", "unavailable"]
    grounded: bool
    risk_level: RiskLevel
    urgency: Urgency
    suggest_escalation: bool
    red_flags: list[str] = []
    sources: list[SourceOut] = []
    provider: str
    notice: Optional[str] = None


class MessageOut(ORM):
    id: int
    role: Literal["user", "assistant"]
    content: str
    meta: Optional[dict[str, Any]] = None
    created_at: datetime


class ChatResponse(BaseModel):
    conversation_id: int
    conversation_title: Optional[str]
    user_message: MessageOut
    message: MessageOut


# ── Conversations ────────────────────────────────────────────────────────────


class ConversationOut(ORM):
    id: int
    title: Optional[str]
    created_at: datetime
    updated_at: datetime


class ConversationDetailOut(ConversationOut):
    messages: list[MessageOut]


class RenameConversationRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)


# ── Escalations ──────────────────────────────────────────────────────────────


class EscalationCreate(BaseModel):
    conversation_id: int
    reason: str = Field(min_length=5, max_length=2000)
    urgency: EscalationUrgency = "routine"
    contact_preference: Optional[str] = Field(default=None, max_length=200)
    consent_to_share: bool


class EscalationEventOut(ORM):
    id: int
    event_type: str
    actor_role: Optional[str]
    from_status: Optional[str]
    to_status: Optional[str]
    note: Optional[str]
    created_at: datetime


class EscalationOut(ORM):
    id: int
    conversation_id: Optional[int]
    status: EscalationStatus
    urgency: EscalationUrgency
    reason: str
    contact_preference: Optional[str]
    clinician_response: Optional[str]
    notification_status: str
    created_at: datetime
    updated_at: datetime
    events: list[EscalationEventOut] = []


class EscalationReviewOut(EscalationOut):
    user_email: str
    user_name: Optional[str]
    assigned_to_email: Optional[str] = None
    context_snapshot: Optional[list[dict[str, Any]]] = None


class EscalationUpdate(BaseModel):
    status: Optional[EscalationStatus] = None
    note: Optional[str] = Field(default=None, max_length=4000)
    clinician_response: Optional[str] = Field(default=None, max_length=8000)
    assign_to_me: bool = False


# ── Documents / admin ────────────────────────────────────────────────────────


class DocumentSourceOut(ORM):
    id: int
    title: str
    source_name: str
    url: Optional[str]
    kind: str
    license: Optional[str]
    chunk_count: int
    created_at: datetime


class DocumentListOut(BaseModel):
    total: int
    items: list[DocumentSourceOut]


class KnowledgeStats(BaseModel):
    sources: int
    chunks: int
    by_kind: dict[str, int]


class RoleUpdate(BaseModel):
    role: Role


class AdminUserOut(UserOut):
    is_active: bool
    last_login_at: Optional[datetime]


class AuditEventOut(ORM):
    id: int
    actor_id: Optional[int]
    action: str
    resource_type: Optional[str]
    resource_id: Optional[str]
    request_id: Optional[str]
    details: Optional[dict[str, Any]]
    created_at: datetime
