# Architecture Overview

## Original architecture (as audited)

```
Browser (Next.js 14, token in localStorage)
   │  fetch http://localhost:8000/api/v1/*  (Bearer JWT)
   ▼
FastAPI (sync) ── auth / chat / conversations / health
   │
   ├─ pipeline/runner.py: 8 steps
   │    1 symptom extraction (LLM)   2 risk (LLM + rules)   3 red flags (substring rules)
   │    4 RAG (JSON embeddings, LIMIT 200, Python cosine)   5 conditions (LLM)
   │    6 advice (LLM)   7 heuristic confidence   8 explanation (LLM)
   │    LLM_PROVIDER=offline → template text for steps 1,2,5,6,8
   ├─ sentence-transformers (PyTorch) all-MiniLM-L6-v2
   ▼
PostgreSQL 16: users, conversations, messages, decision_logs, medical_documents (create_all)
```


## Final architecture (v2.3)

```
Browser ──HTTPS──▶ Next.js 16 (Vercel or container)
                   │ static pages + same-origin rewrite /api/* → BACKEND_URL
                   ▼
             FastAPI 0.168 (Render Docker / container, 1 worker)
             ├─ middleware: request id, security headers, CORS allow-list, error envelope
             ├─ auth: bcrypt, JWT (HS256, `ver` revocation) in httpOnly SameSite=Lax cookie,
             │        CSRF header for unsafe cookie requests, roles user/clinician/admin, rate limits
             ├─ /chat → assistant.handle_turn
             │     1 store user message (commit first)
             │     2 safety.screen  — deterministic emergency / self-harm / risk rules, negation-aware
             │        └─ emergency → fixed guidance, no LLM
             │     3 smalltalk → fixed reply
             │     4 condense follow-up into standalone query (LLM, uses recent history)
             │     5 retrieval: pgvector cosine (HNSW) + Postgres full-text, RRF fusion,
             │        similarity gate 0.66, ≤2 chunks/source
             │     6 generation: one JSON call (answer, cited sources, risk, escalate?) with
             │        history + rolling summary; invalid [n] citations stripped
             │        └─ LLM missing/failing → extractive quotes with an explicit notice
             │     7 store assistant message + meta (sources, risk, mode) + DecisionLog
             ├─ conversations: list/search/rename/delete (CASCADE), owner-scoped (404 otherwise)
             ├─ escalations: consented snapshot → queue → in_review → responded → closed;
             │     optional webhook (no PHI); clinician console; event timeline
             ├─ admin: knowledge stats, upload PDF/TXT/MD (validated), roles, audit log
             └─ health (/health liveness, /ready DB+migrations+index, /status truthful AI info)
                   ▼
             PostgreSQL 16 + pgvector (Neon or container)
             users · conversations · messages · decision_logs · document_sources · document_chunks
             (vector(384) HNSW, tsvector GIN) · escalations · escalation_events · audit_events
             Alembic migrations (0001 legacy baseline, 0002 v2.3), advisory-locked auto-migrate
```

* **Embeddings**: fastembed ONNX `BAAI/bge-small-en-v1.5` (384-d), baked into the backend image; no PyTorch.
* **Knowledge**: MedQuAD (CC BY 4.0) — 5,476 NIH/CDC documents → 29,540 chunks; plus admin uploads.
* **LLM**: provider-agnostic (`openai_compatible` covers OpenAI, Groq, OpenRouter, Ollama; or `anthropic`); `none` gives extractive mode.
* **Privacy**: audit events never contain message text; IPs stored as keyed hashes; escalation webhooks carry no PHI.
