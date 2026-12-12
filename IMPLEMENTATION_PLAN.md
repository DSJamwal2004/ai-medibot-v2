# Implementation Plan

Derived from `PROJECT_AUDIT.md`. Status column is updated as work completes (see bottom of file for the final state).

## Architectural decisions (ADR log)

### ADR-1 Keep FastAPI + Next.js + PostgreSQL
* **Current:** FastAPI (sync SQLAlchemy 2), Next.js 14 App Router, PostgreSQL 16.
* **Problem:** The stack is fine; the defects are in the AI layer, data layer and security, not the frameworks.
* **Decision:** Keep the stack. Upgrade Next.js to the current major (16.x) + React 19 to clear CVEs (H9). Keep sync endpoints (FastAPI runs them in a threadpool; DB and LLM I/O are blocking-but-bounded with timeouts).
* **Risk:** Next major upgrade may need code changes — small codebase, acceptable.

### ADR-2 pgvector + hybrid retrieval replaces JSON embeddings
* **Current:** JSON arrays, Python cosine over `LIMIT 200` rows (H5).
* **Decision:** `pgvector` `vector(384)` column with an HNSW cosine index, plus a PostgreSQL full-text `tsvector` (generated column, GIN index). Retrieval = vector top-N + keyword top-N fused with Reciprocal Rank Fusion, then a minimum-similarity gate so the bot **abstains** instead of citing unrelated text (C6).
* **Why:** One database for everything (simplest ops), pgvector is supported by Neon/Supabase/RDS, hybrid search handles exact medical terms (drug names, acronyms) that small embedding models miss.

### ADR-3 fastembed (ONNX) `BAAI/bge-small-en-v1.5` replaces sentence-transformers/PyTorch
* **Problem:** PyTorch makes a 2 GB+ image and does not fit 512 MB hosts (H10).
* **Decision:** `fastembed` (ONNX Runtime, no torch), 384-dim bge-small. Measured locally: ~700 embeddings/s on CPU. Model is baked into the Docker image at build time so cold starts do not download it.
* **Trade-off:** English-only model; acceptable for MedQuAD (English).

### ADR-4 Grounded single-call generation replaces the 5-call pipeline
* **Problem:** 5 sequential LLM calls, no memory, no citation discipline, offline templates (C3, C4, H6, H13).
* **Decision:** Per turn:
  1. Deterministic safety screen (rewritten red-flag engine with word-boundary regexes, typo variants and negation handling — C7). Emergencies short-circuit with a fixed, safe message and suggest escalation; no LLM involved.
  2. Small-talk detection (greetings/thanks) → short deterministic-free LLM reply or, without an LLM, an honest capability message.
  3. Query condensation: if the conversation has history, one short LLM call rewrites the follow-up into a standalone query for retrieval.
  4. Hybrid retrieval (ADR-2) over the user's query.
  5. One generation call with a system prompt (safety rules), the last N turns of **this conversation only** (token-budgeted) plus a rolling summary, and numbered sources. The model must return JSON: answer (markdown), cited source numbers, `grounded`, `risk_level`, `suggest_escalation`.
  6. Post-validation: drop citation numbers that were not supplied; if the model cites nothing the answer is labelled "general information, not from the knowledge base".
* **No LLM configured:** the API answers truthfully that AI generation is unavailable and returns the most relevant knowledge-base passages verbatim with their real sources (extractive mode). No templated "assessment" is produced.
* **Removed:** numeric "condition confidence" and the heuristic "confidence score" (false precision, H13).

### ADR-5 LLM provider abstraction
* Providers: `openai_compatible` (OpenAI, Groq, OpenRouter, Together, Ollama, vLLM — any `/v1/chat/completions` endpoint), `anthropic` (Messages API), `none`.
* One interface `LLMClient.complete(system, messages, json_mode)`, timeouts, one retry on 429/5xx, typed errors. Failures degrade to extractive mode with an explicit notice — never a fake answer.

### ADR-6 Alembic migrations with legacy-safe baseline
* `0001_baseline` reproduces the original schema exactly. On startup / `migrate` command: if tables exist but no `alembic_version`, the DB is stamped at `0001` (keeps existing users/conversations), then upgraded. `0002` adds pgvector, roles, audit, escalations, document sources/chunks, cascades and indexes, and drops the fabricated `medical_documents` seed (C5).

### ADR-7 Auth: httpOnly cookie through same-origin proxy, roles, revocation
* Frontend calls `/api/*` on its own origin; Next.js rewrites to the backend → cookies are first-party on any host (Vercel + Render).
* JWT in an `HttpOnly; Secure; SameSite=Lax` cookie (Bearer header still accepted for API clients/tests). Unsafe methods with cookie auth require `X-Requested-With` (CSRF defence; custom headers cannot be sent cross-site without passing CORS).
* `users.token_version` revokes all sessions on password change/logout-all. Roles: `user`, `clinician`, `admin`. Argon2/bcrypt via `bcrypt` directly (drop passlib), server-side password policy.
* Startup refuses to run in staging/production with a weak/default `SECRET_KEY` (C2).

### ADR-8 Escalation workflow (truthful)
* `escalations` + `escalation_events` tables. User requests review for a conversation (reason, urgency, optional contact preference, explicit consent to share the conversation with clinicians). Status: `requested → in_review → responded → closed` (or `cancelled`). Clinicians/admins see the queue, conversation transcript, add notes/response; every change is an event + audit entry.
* Optional outbound notification via `ESCALATION_WEBHOOK_URL` (e.g. Slack/Teams/incoming webhook). The UI only says "a clinician has been notified" when the webhook call succeeded; otherwise "queued for clinician review". No doctor contact is implied otherwise.

### ADR-9 Audit logging
* `audit_events` (actor, action, resource, ip-hash, user-agent family, metadata **without message content**). Logged: register, login success/failure, logout, password change, account deletion, conversation delete, escalation create/update, document upload/delete, role changes.

### ADR-10 Knowledge base: MedQuAD + uploaded documents
* MedQuAD (Ben Abacha & Demner-Fushman, 2019; CC BY 4.0; Q&A pairs from NIH websites). Only subsets that still contain answers are ingested; each chunk keeps the original NIH page URL and source name for citation.
* Admin upload endpoint for PDF/TXT/MD (size-limited, MIME + magic-byte checked, parsed with `pypdf`, never executed, stored as text chunks; original bytes not kept).
* The fabricated seed documents are removed.

### ADR-11 Deployment target
* Frontend: Vercel (Next.js native). Backend: Render web service from the Dockerfile (`render.yaml` blueprint). Database: Neon Postgres (pgvector supported, free plan 1 GB/project).
* Render free instances (512 MB, 0.1 CPU) sleep after 15 min and take ~1 min to wake; recommended Starter plan for real use. Neon free scales to zero after 5 min.
* CI: GitHub Actions — backend lint + tests against a pgvector service container, frontend type-check/lint/build.

## Work items

| # | Item | Fixes | Priority | Status |
|---|---|---|---|---|
| 1 | Config validation, secret rotation, `.env.example` without secrets | C1, C2 | Critical | Done |
| 2 | Models + Alembic (baseline + upgrade), cascades, indexes, pgvector | C8, H4, H5 | Critical | Done |
| 3 | Auth rewrite (cookies, CSRF, roles, token_version, password policy, rate limits) | H1–H3, H8 | Critical | Done |
| 4 | Red-flag engine rewrite + tests | C7 | Critical | Done |
| 5 | LLM abstraction, RAG (hybrid), grounded generation, memory, extractive mode | C3, C4, C6, H6, H13 | Critical | Done |
| 6 | MedQuAD ingestion + document upload; remove fabricated seed | C5, M10 | Critical | Done |
| 7 | Conversations API (rename, delete, messages with stored metadata) | H11, M8 | High | Done |
| 8 | Escalation workflow + clinician console | H7 | High | Done |
| 9 | Audit log, request IDs, security headers, health/readiness, prod docs off | H8, M4, M9 | High | Done |
| 10 | Frontend rebuild on Next 16: landing, auth, chat, sources, escalation, history, settings, clinician/admin console, accessibility, honest status | H9, H11, H12, M8 | High | Done |
| 11 | Tests: unit, API integration on real Postgres, isolation, RAG evaluation, e2e browser checks | M7 | High | Done |
| 12 | Docker (slim images), compose, CI, Render/Vercel configs, docs | H10, M1–M3, M6 | High | Done |
| 13 | Deployment | — | Blocked on accounts/keys (see DEPLOYMENT.md) | Blocked on accounts |
