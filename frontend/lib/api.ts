/**
 * Typed client for the MediBot API. All calls go to the same origin (/api/v1/*), which Next.js proxies to
 * the backend. Authentication is an httpOnly cookie; the X-Requested-With header is the CSRF guard.
 */

const API = "/api/v1";

export class ApiError extends Error {
  constructor(public status: number, message: string, public retryAfter?: number) {
    super(message);
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  headers.set("X-Requested-With", "medibot");
  if (init.body && !(init.body instanceof FormData)) headers.set("Content-Type", "application/json");
  let res: Response;
  try {
    res = await fetch(`${API}${path}`, { ...init, headers, credentials: "same-origin", cache: "no-store" });
  } catch {
    throw new ApiError(0, "Can't reach the server. Check your connection — the server may be waking up; try again in a minute.");
  }
  if (res.status === 204) return undefined as T;
  const body = await res.json().catch(() => null);
  if (!res.ok) {
    let message = body?.detail ?? (res.status >= 500 ? "The server had a problem. Please try again." : res.statusText);
    if (res.status === 502 || res.status === 503 || res.status === 504) {
      message = "The server is starting up or temporarily unavailable. Please try again in a minute.";
    }
    const retry = Number(res.headers.get("Retry-After")) || undefined;
    throw new ApiError(res.status, String(message), retry);
  }
  return body as T;
}

const json = (method: string, data?: unknown): RequestInit => ({
  method,
  body: data === undefined ? undefined : JSON.stringify(data),
});

// ── Types ─────────────────────────────────────────────────────────────────────

export type Role = "user" | "clinician" | "admin";
export type RiskLevel = "low" | "medium" | "high";
export type Urgency = "none" | "consult_doctor" | "emergency";
export type EscalationStatus = "requested" | "in_review" | "responded" | "closed" | "cancelled";
export type EscalationUrgency = "routine" | "soon" | "urgent";

export interface User {
  id: number;
  email: string;
  full_name: string | null;
  role: Role;
  created_at: string;
}

export interface Source {
  number: number;
  chunk_id: number;
  source_id: number;
  title: string;
  source_name: string;
  url: string | null;
  excerpt: string;
  similarity: number;
  cited: boolean;
}

export interface AssistantMeta {
  mode: "generated" | "extractive" | "emergency" | "smalltalk" | "unavailable";
  grounded: boolean;
  risk_level: RiskLevel;
  urgency: Urgency;
  suggest_escalation: boolean;
  red_flags: string[];
  sources: Source[];
  provider: string;
  notice: string | null;
}

export interface Message {
  id: number;
  role: "user" | "assistant";
  content: string;
  meta: AssistantMeta | null;
  created_at: string;
}

export interface Conversation {
  id: number;
  title: string | null;
  created_at: string;
  updated_at: string;
}

export interface ConversationDetail extends Conversation {
  messages: Message[];
}

export interface ChatResponse {
  conversation_id: number;
  conversation_title: string | null;
  user_message: Message;
  message: Message;
}

export interface EscalationEvent {
  id: number;
  event_type: string;
  actor_role: string | null;
  from_status: string | null;
  to_status: string | null;
  note: string | null;
  created_at: string;
}

export interface Escalation {
  id: number;
  conversation_id: number | null;
  status: EscalationStatus;
  urgency: EscalationUrgency;
  reason: string;
  contact_preference: string | null;
  clinician_response: string | null;
  notification_status: "not_configured" | "sent" | "failed";
  created_at: string;
  updated_at: string;
  events: EscalationEvent[];
}

export interface EscalationReview extends Escalation {
  user_email: string;
  user_name: string | null;
  assigned_to_email: string | null;
  context_snapshot: { role: string; content: string; created_at: string | null; risk_level?: string | null }[] | null;
}

export interface ServerStatus {
  version: string;
  ai_generation: boolean;
  provider: string;
  emergency_number: string;
  escalation_notifications: boolean;
}

export interface DocumentSource {
  id: number;
  title: string;
  source_name: string;
  url: string | null;
  kind: string;
  license: string | null;
  chunk_count: number;
  created_at: string;
}

export interface AdminUser extends User {
  is_active: boolean;
  last_login_at: string | null;
}

export interface AuditEvent {
  id: number;
  actor_id: number | null;
  action: string;
  resource_type: string | null;
  resource_id: string | null;
  request_id: string | null;
  details: Record<string, unknown> | null;
  created_at: string;
}

// ── Endpoints ─────────────────────────────────────────────────────────────────

export const api = {
  status: () => request<ServerStatus>("/status"),

  register: (d: { email: string; password: string; full_name?: string; accept_terms: boolean }) =>
    request<{ user: User }>("/auth/register", json("POST", d)),
  login: (email: string, password: string) => request<{ user: User }>("/auth/login", json("POST", { email, password })),
  logout: () => request<void>("/auth/logout", json("POST")),
  logoutAll: () => request<void>("/auth/logout-all", json("POST")),
  me: () => request<User>("/auth/me"),
  updateProfile: (full_name: string) => request<User>("/auth/me", json("PATCH", { full_name })),
  changePassword: (current_password: string, new_password: string) =>
    request<{ user: User }>("/auth/change-password", json("POST", { current_password, new_password })),
  deleteAccount: (password: string) => request<void>("/auth/me", json("DELETE", { password })),

  chat: (message: string, conversation_id?: number) =>
    request<ChatResponse>("/chat", json("POST", { message, conversation_id })),
  conversations: (q?: string) => request<Conversation[]>(`/conversations${q ? `?q=${encodeURIComponent(q)}` : ""}`),
  conversation: (id: number) => request<ConversationDetail>(`/conversations/${id}`),
  renameConversation: (id: number, title: string) => request<Conversation>(`/conversations/${id}`, json("PATCH", { title })),
  deleteConversation: (id: number) => request<void>(`/conversations/${id}`, json("DELETE")),

  createEscalation: (d: {
    conversation_id: number;
    reason: string;
    urgency: EscalationUrgency;
    contact_preference?: string;
    consent_to_share: boolean;
  }) => request<Escalation>("/escalations", json("POST", d)),
  myEscalations: () => request<Escalation[]>("/escalations"),
  cancelEscalation: (id: number) => request<Escalation>(`/escalations/${id}/cancel`, json("POST")),

  reviewQueue: (status?: EscalationStatus) =>
    request<EscalationReview[]>(`/clinician/escalations${status ? `?status=${status}` : ""}`),
  reviewDetail: (id: number) => request<EscalationReview>(`/clinician/escalations/${id}`),
  reviewUpdate: (
    id: number,
    d: { status?: EscalationStatus; note?: string; clinician_response?: string; assign_to_me?: boolean },
  ) => request<EscalationReview>(`/clinician/escalations/${id}`, json("PATCH", d)),

  knowledgeStats: () => request<{ sources: number; chunks: number; by_kind: Record<string, number> }>("/admin/knowledge/stats"),
  documents: (p: { q?: string; kind?: string; offset?: number; limit?: number }) => {
    const qs = new URLSearchParams(Object.entries(p).filter(([, v]) => v !== undefined && v !== "").map(([k, v]) => [k, String(v)]));
    return request<{ total: number; items: DocumentSource[] }>(`/admin/documents?${qs}`);
  },
  uploadDocument: (form: FormData) => request<DocumentSource>("/admin/documents", { method: "POST", body: form }),
  deleteDocument: (id: number) => request<void>(`/admin/documents/${id}`, json("DELETE")),
  users: (q?: string) => request<AdminUser[]>(`/admin/users${q ? `?q=${encodeURIComponent(q)}` : ""}`),
  setRole: (id: number, role: Role) => request<AdminUser>(`/admin/users/${id}/role`, json("PATCH", { role })),
  audit: () => request<AuditEvent[]>("/admin/audit?limit=200"),
};
