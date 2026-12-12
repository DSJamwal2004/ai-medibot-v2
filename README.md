# MediBot v2.3 — health information assistant with sources

MediBot answers general health questions using retrieval-augmented generation over ~5,500 NIH and CDC
articles (MedQuAD), cites the passages it used, recognises possible emergencies with deterministic
rules before any AI runs, and lets users ask for a clinician to review a conversation.

**Live demo:** https://medibot-v23.vercel.app (free tier — the first request after 15 minutes idle takes about a minute).

> **MediBot is not a doctor.** It gives general information, can be wrong, and must not be used for
> emergencies. Do not use it with real patient data until you have completed the checks in
> [DEPLOYMENT.md](DEPLOYMENT.md) and [RISK_REGISTER.md](RISK_REGISTER.md).

## Features
* **Grounded answers with citations** — hybrid search (pgvector + Postgres full-text, RRF) with an
  evidence gate; answers cite `[n]` sources that link to the original NIH/CDC page. Out-of-scope
  questions get an honest "I don't have a source for that".
* **Safety first** — negation-aware emergency, self-harm, pregnancy and infant rules short-circuit to
  fixed guidance with the configured emergency number and crisis lines.
* **Conversation memory** — follow-up questions are rewritten into standalone queries; recent turns
  plus a rolling summary are sent to the model.
* **Works without an LLM** — with `LLM_PROVIDER=none` (or if the provider fails) MediBot quotes the
  most relevant passages and says so clearly.
* **Clinician review workflow** — consented conversation snapshot → queue → in review → responded →
  closed, with a timeline, internal notes and an optional webhook notification (no PHI).
* **Accounts & privacy** — httpOnly cookie sessions, CSRF protection, roles (user/clinician/admin),
  rate limits, sign out everywhere, account deletion, audit log without message content.
* **Admin console** — knowledge-base stats, PDF/TXT/MD upload with validation, user roles, audit log.

## Stack
Next.js 16 · React 19 · Tailwind 4 | FastAPI 0.168 · SQLAlchemy 2.1 · Alembic | PostgreSQL 16 +
pgvector | fastembed (ONNX `bge-small-en-v1.5`) | any OpenAI-compatible LLM API or Anthropic.
See [ARCHITECTURE_OVERVIEW.md](ARCHITECTURE_OVERVIEW.md).

## Quick start (Docker)
```bash
cp .env.example .env            # set SECRET_KEY and POSTGRES_PASSWORD; LLM_* optional
docker compose up --build       # http://localhost:3000
```
Then load the knowledge base and create an admin (see [DEPLOYMENT.md](DEPLOYMENT.md#self-hosting-with-docker-compose)).

## Local development
Requirements: Python 3.12, Node 22, Docker (for Postgres).
```bash
# database
docker run -d --name medibot-pg -p 55432:5432 -e POSTGRES_USER=medibot \
  -e POSTGRES_PASSWORD=<choose one> -e POSTGRES_DB=medibot pgvector/pgvector:pg16
cp .env.example .env            # DATABASE_URL=postgresql+psycopg://medibot:<pw>@localhost:55432/medibot

# backend
cd backend
python -m venv .venv && .venv/Scripts/activate      # or source .venv/bin/activate
pip install -r requirements-dev.txt
uvicorn app.main:app --reload                       # migrates on start (AUTO_MIGRATE=true)
git clone https://github.com/abachaa/MedQuAD.git ../../MedQuAD
python -m app.scripts.ingest_medquad --path ../../MedQuAD   # ~1 h on CPU, idempotent
python -m app.scripts.create_user --email you@example.com --role admin

# frontend
cd ../frontend && npm ci && npm run dev            # http://localhost:3000, proxies /api to :8000
```

### Choosing an LLM
Set in `.env` (examples in `.env.example`):
```
LLM_PROVIDER=openai_compatible     # or anthropic, or none
LLM_MODEL=...
LLM_API_KEY=...
LLM_BASE_URL=...                   # e.g. https://api.groq.com/openai/v1 or http://localhost:11434/v1
```
The `/api/v1/status` endpoint and the UI always show which mode is active.

## Tests
```bash
cd backend && pytest tests -q            # needs the Postgres container; uses database medibot_test
ruff check app tests
python -m app.scripts.eval_retrieval     # retrieval quality on the ingested index
cd ../frontend && npm run typecheck && npm run lint && npm run build
```
Results: [TEST_REPORT.md](TEST_REPORT.md).

## Documentation
| File | Contents |
|---|---|
| [PROJECT_AUDIT.md](PROJECT_AUDIT.md) | Audit of v2.2 with classified findings |
| [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md) | Architectural decisions (ADRs) and work items |
| [ARCHITECTURE_OVERVIEW.md](ARCHITECTURE_OVERVIEW.md) | Before/after architecture |
| [RISK_REGISTER.md](RISK_REGISTER.md) | Open risks and mitigations |
| [TEST_REPORT.md](TEST_REPORT.md) | What was tested and how |
| [DEPLOYMENT.md](DEPLOYMENT.md) | Vercel + Render + Neon deployment, backups |
| [PROJECT_STATUS.md](PROJECT_STATUS.md) | Current state and what remains |

## Data attribution
MedQuAD: Ben Abacha A. & Demner-Fushman D., "A question-entailment approach to question answering",
*BMC Bioinformatics* 20, 511 (2019). CC BY 4.0. Content from NIH and CDC websites, collected ~2017–2019.
