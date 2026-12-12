# AI MediBot v2.2 — Initial Technical Audit

Audit date: 2026-12-12 · Scope: the whole repository at commit `de36268` (working tree clean before work started).
This audit was done **before any change was made**. Findings say whether they are **Verified** (reproduced, or read directly in code with an unambiguous result) or **Suspected** (likely, not yet reproduced).

Severity: **Critical** = must fix before deployment · **High** = important functionality/reliability · **Medium** = needed for a professional product · **Low** = polish.

## 1. What was inspected

* Every file under `backend/app` (API, core, db, models, schemas, services, pipeline, prompts, scripts), `backend/tests`, `backend/Dockerfile`, `requirements.txt`.
* Every file under `frontend/app`, `frontend/components`, `frontend/lib`, configs, `Dockerfile`.
* `docker-compose.yml`, `.env`, `.env.example`, `.gitignore`, `README.md`, git history (4 commits, remote `origin` on GitHub).
* Executed: existing backend test-suite (Python 3.12 venv), `next build`, `npm audit`.

## 2. Evidence from execution

| Check | Result |
|---|---|
| `pytest tests` | **41 passed, 1 failed** (`test_slurred_speech`: "my speech is slurred" is not detected as a stroke sign) |
| Pipeline tests mocking | Tests patch `app.services.llm_client.call_llm`, but every step does `from app.services.llm_client import call_llm`, so the mock never applies. Tests pass only because the offline fallbacks happen to satisfy loose assertions. **Verified.** |
| `next build` | Succeeds (Next 14.2.5). |
| `npm audit --omit=dev` | **1 critical, 3 high** vulnerabilities (all in `next@14.2.5`). |
| `cmp .env .env.example` | Files are **identical** — see C1. |

## 3. Findings

### Critical

| ID | Finding | Status |
|---|---|---|
| C1 | **JWT signing secret committed and pushed.** `.env.example` is byte-identical to `.env` and contains the real 64-hex `SECRET_KEY`; it was committed in `1361500` and pushed to `github.com/DSJamwal2004/ai-medibot-v2`. Anyone with the repo can forge login tokens for any deployment using that key. | Verified |
| C2 | **Insecure default secret.** `config.py` falls back to `SECRET_KEY="change-me-in-production…"`; there is no startup validation, so a deployment missing the variable silently runs with a public key. | Verified |
| C3 | **Conversation memory does not work.** `chat.py` passes `history` into the pipeline but no step ever reads `ctx.conversation_history`. In addition `get_conversation_history` orders ascending and applies `LIMIT`, returning the **oldest** 8 messages, not the latest. Follow-up questions are answered without context. | Verified (code) |
| C4 | **Default mode returns canned, unrelated answers.** With `LLM_PROVIDER=offline` (the shipped default, and the value in `.env`), every non-emergency message — including "hello" or "When should I see a doctor for a cold?" — gets the same template ("your symptoms appear to be mild… rest, stay hydrated"). This is simulated AI output presented as an assessment. | Verified (code) |
| C5 | **Fabricated source attributions.** `seed_documents.py` contains texts written in the repo but labelled "WHO Primary Care Guidelines", "NHS Drug Formulary", "NIH Neurology Guidelines", with dosages, and no URLs. The UI displays these as citations. This is misleading medical sourcing. | Verified |
| C6 | **RAG shows irrelevant citations.** When no document reaches `RAG_MIN_SCORE`, `rag_service.retrieve` falls back to the top 2 documents anyway and the UI shows them as sources. | Verified (code) |
| C7 | **Red-flag detector is plain substring matching.** False negatives ("my speech is slurred" — failing test; "chest hurts"; "can't breath"), and false positives with no negation handling ("no chest pain", "what causes chest pain?" → emergency screen). It is the only emergency safeguard. | Verified (test + code) |
| C8 | **Deleting a conversation with messages fails.** `Message.conversation_id` is `NOT NULL` with no `ON DELETE CASCADE` and the ORM relationship has no cascade, so `db.delete(conv)` makes SQLAlchemy set the FK to NULL → integrity error → HTTP 500. | Suspected (will be reproduced in tests) |

### High

| ID | Finding | Status |
|---|---|---|
| H1 | Access token stored in `localStorage` (readable by any XSS); no server-side logout or revocation; 60 min tokens with no refresh flow. | Verified |
| H2 | No server-side password policy; `hash_password` silently truncates to 72 bytes; `passlib` 1.7.4 is unmaintained and needs `bcrypt` pinned to 4.0.1 to work. | Verified |
| H3 | No rate limiting anywhere (login brute force, registration spam, LLM cost abuse on `/chat`). `ChatRequest.message` has no length limit. | Verified |
| H4 | No migrations. Alembic is a dependency but unused; `main.py` runs `create_all` only if the `users` table is absent, so any schema change is never applied to an existing DB. | Verified |
| H5 | RAG does not scale and silently ignores data: embeddings are JSON arrays; `retrieve` loads `LIMIT 200` rows and scores in Python, so documents beyond the first 200 are never searched. No chunking, no full-text component. | Verified |
| H6 | 5 sequential LLM calls per message, each with 30 s timeout and 2 attempts (worst case ≈ 5 min per request); each step re-sends context. | Verified |
| H7 | No doctor-escalation workflow exists. `should_escalate` is a boolean in the response only — nothing is stored, routed, reviewed or tracked. | Verified |
| H8 | No roles (all users equal), no audit log of security events (logins, deletions, access). | Verified |
| H9 | `next@14.2.5` has known critical/high CVEs; Next 14 is out of support. | Verified (npm audit) |
| H10 | Backend image ships PyTorch (`requirements.txt` pins `torch==2.9.0+cpu` while the Dockerfile first installs `2.5.1+cpu`, so it is installed twice). Image ≈ 2 GB+ and the model needs far more RAM than free/low-cost hosts provide. | Verified (files) |
| H11 | Reloading a conversation loses all structured data (sources, risk, steps) — only the advice text is returned by `/conversations/{id}`. | Verified |
| H12 | UI shows a permanent green "AI Active" badge even in offline mode; register page claims "We never share your medical conversations" although messages are sent to third-party LLM APIs when one is configured. Both are untrue statements in a health product. | Verified |
| H13 | Condition prediction outputs named conditions with numeric "confidence", and a heuristic overall "confidence score" that mixes unrelated signals. Presented to users this reads as a diagnosis with false precision. | Verified |

### Medium

| ID | Finding | Status |
|---|---|---|
| M1 | Fresh-clone Docker build of the frontend fails: `frontend/public` is empty, git does not track empty folders, and the Dockerfile `COPY`s it. | Suspected |
| M2 | `NEXT_PUBLIC_API_URL` is passed at container **runtime** in compose, but Next inlines it at **build** time — only works by accident because the default is `localhost:8000`. | Verified |
| M3 | docker-compose hard-codes DB credentials and publishes Postgres on 5432; deprecated `version:` key. | Verified |
| M4 | `/docs` and `/redoc` always exposed; no security headers; no request IDs; error handler swallows exceptions with a generic message but also logs raw LLM output (`Raw: …`) at warning level. | Verified |
| M5 | Pydantic v1 idioms (`class Config`, `.dict()`) — 65 deprecation warnings. | Verified |
| M6 | Stray empty folders created by a failed brace expansion: `{backend…}` and `frontend/{app…}`. | Verified |
| M7 | No CI, no lint/type check for backend, no frontend tests. | Verified |
| M8 | No user profile/settings (change password, delete account/data). No conversation rename. | Verified |
| M9 | Health endpoint is a single route returning 200 even when DB is down; no separate readiness. | Verified |
| M10 | No upload/ingestion pipeline for documents (PDF), despite the RAG design. MedQuAD/PDFs referenced by the brief are not in the repository. | Verified |

### Low

* README contains broken markdown (a stray "```md" fence), overstated claims ("production-grade", "no hallucination risk").
* No accessibility labelling on icon-only buttons; dark-only theme with low-contrast greys (`text-slate-600/700` on near-black).
* `uvicorn --workers 2` in the image doubles memory on small hosts.

## 4. AI / RAG pipeline — does it actually work?

`User query → symptom extraction (LLM) → risk (LLM+rules) → red flags (rules) → retrieval → conditions (LLM) → advice (LLM) → confidence (heuristic) → explanation (LLM) → persist advice text only.`

* **Offline (shipped default):** no LLM; responses are templates chosen by risk level; retrieval runs but its text is not used for anything except the citation list. The chatbot is **not** using retrieved information.
* **With a provider:** retrieved text is pasted into the condition/advice prompts, but the model is not asked to cite, citations are not validated, and there is no abstention rule — the citation list is always "whatever was retrieved", whether or not used.
* Conversation context is never used (C3). Conversations cannot leak into each other (queries are scoped by conversation id), but the memory feature does not exist.
* Greetings / non-medical questions go through symptom triage and return triage advice.

## 5. Database

Tables: `users`, `conversations`, `messages`, `decision_logs`, `medical_documents`. FKs exist but no `ON DELETE` rules, no index on `messages.conversation_id`, `conversations.user_id`, no check constraints on `role`, no migrations, embeddings in JSON (no pgvector despite the brief). Pool `10+20` per worker × 2 workers can exceed free managed-Postgres connection limits.

## 6. Security & privacy

* Healthcare data: messages are health information. No consent text, no data deletion, no retention policy, and data is sent to LLM vendors without disclosure (H12).
* Regulatory: the intended jurisdiction is not stated in the repo. Depending on where it is deployed this may fall under e.g. GDPR (special-category health data, EU/UK), India's DPDP Act 2023, or HIPAA (US, only if operated by/for a covered entity). **No compliance is claimed**; see `RISK_REGISTER.md`.
* SQL injection: ORM used throughout — no raw SQL with user input found. XSS: React escapes text; no `dangerouslySetInnerHTML` found.
* CORS: origins from env, `allow_credentials=True` with all methods/headers — acceptable only with a strict origin list.

## 7. Conclusion

The project is a well-organised prototype with a good safety idea (deterministic emergency layer) but it is **not functional as a RAG medical assistant**: memory is missing, the default mode fakes answers, sources are mis-attributed, the vector store is a JSON column, and there is no escalation workflow, migrations, rate limiting or role model. The plan in `IMPLEMENTATION_PLAN.md` keeps the FastAPI + Next.js + PostgreSQL stack and rebuilds the AI layer, data layer and security around it.
