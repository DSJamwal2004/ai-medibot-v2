# Project Status

## Initial state (2026-12-12, before changes)

| Area | State |
|---|---|
| Frontend | Builds. Login/register/chat work against the API. No landing page, settings, escalation UI or conversation rename. Next 14.2.5 has 1 critical + 3 high CVEs. Structured data lost when reopening a conversation. Misleading "AI Active" badge and privacy claim. |
| Backend | Starts. Auth, chat, conversation list/get work. Delete conversation with messages expected to fail (FK). No rate limits, roles, audit, migrations, escalation. |
| AI | Default `offline` mode returns templates. With a provider: 5 sequential calls, no memory, no citation discipline. |
| RAG | 10 hand-written documents with fabricated WHO/NHS/NIH attributions, JSON embeddings, top-2 fallback even when irrelevant. |
| Database | 5 tables via `create_all`, no migrations, no cascades, no pgvector. |
| Security | Real JWT secret committed and pushed; insecure default secret; token in localStorage. |
| Tests | 42 tests, 41 pass; LLM mocks ineffective. |
| DevOps | Compose works locally (suspected frontend build failure on clean clone). No CI. No deployment. |


## Current state (v2.3, 2026-12-12)

| Area | State | Evidence |
|---|---|---|
| Frontend | Rebuilt on Next 16 / React 19: landing, register (consent) / login, chat with sidebar (search, rename, delete), cited answers, risk and emergency banners, clinician-review dialog, requests page, settings (profile, password, sign out everywhere, delete account), clinician console, admin console, privacy page, 404. Responsive; labelled controls; honest AI-status banner. | typecheck, lint, build; browser walkthrough |
| Backend | All endpoints implemented with role checks, ownership scoping, rate limits, audit log, request ids, security headers, health/readiness/status. | 126 tests pass |
| AI / RAG | Hybrid pgvector + full-text retrieval with evidence gate over 29,540 MedQuAD chunks; grounded single-call generation with validated citations; follow-up condensation; rolling summary; deterministic emergency screen; extractive fallback. | tests + retrieval eval (20/20, 8/8) + real local model (Qwen 2.5 3B) |
| Memory | Create/continue/rename/delete/search conversations; bounded history (10 messages / 6,000 chars) + summary; strict per-user isolation. | tests + live check |
| Escalation | Consented snapshot, queue, assign, respond, close, cancel, timeline, internal notes, optional webhook with truthful status. | tests + browser |
| Database | Alembic migrations (legacy baseline + v2.3), cascades, indexes, HNSW + GIN; backup/restore and KB copy documented and tried. | migration + restore checks |
| Security | Leaked secret rejected by hash; strict production config validation; httpOnly cookies + CSRF header; bcrypt; token revocation; upload validation; no secrets in repo; 0 known vulnerable deps. | tests, pip-audit, npm audit |
| DevOps | Slim Dockerfiles, compose, GitHub Actions CI, `render.yaml`, Vercel instructions. | compose run verified; CI green on GitHub (PR #1, merged 2026-12-12) |
| Deployment | **Live since 2026-12-12** (free tiers): frontend https://medibot-v23.vercel.app (Vercel), API https://medibot-api-v23.onrender.com (Render, Singapore), database Neon `medibot-v23` (Postgres 16 + pgvector, Singapore), LLM Groq `qwen/qwen3.8-27b`. Pushes to `main` redeploy both. | live checks in TEST_REPORT.md |

### Remaining / owner actions
1. Never reuse the leaked `SECRET_KEY` (production uses a Render-generated one); optionally rewrite history.
2. Review Groq's data-use terms before any real user data is sent to it.
3. Move off free tiers before real users: the Render free API sleeps after 15 min idle (~1 min wake-up)
   and has 512 MB RAM.
4. Before real patients: legal/compliance review, clinical review of answers, staff the clinician queue (RISK_REGISTER R2–R5, R11).
