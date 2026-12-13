# Test Report — MediBot v2.3

Date: 2026-12-12 · Machine: Windows 11, Python 3.12, Node 22, Docker Desktop, PostgreSQL 16 + pgvector 0.8 (container).

## Summary

| Suite | Result |
|---|---|
| Backend unit + API integration (pytest, real Postgres) | **130 passed**, 0 failed (≈37 s) |
| Backend lint (ruff) | clean |
| Python dependency audit (pip-audit) | no known vulnerabilities |
| Frontend type-check (tsc) | clean |
| Frontend lint (eslint, next config) | 0 errors, 5 warnings (`react-hooks/set-state-in-effect` on data-fetching effects, downgraded to warning deliberately) |
| Frontend production build (next build) | success, 11 routes |
| npm audit | 0 vulnerabilities |
| Retrieval evaluation on the full MedQuAD index | hit@5 20/20 in-scope; 8/8 out-of-scope rejected at gate 0.66; overlapping names: top-1 12/12, precision@5 0.93 |
| Browser end-to-end walkthrough (built-in browser, prod build) | passed — details below |
| Live API isolation check | passed |
| KB copy procedure (pg_dump → fresh DB) | passed (29,540 chunks, ~1 min) |
| Docker images / compose | built and run end to end — details below |
| Real LLM generation (local Qwen 2.5 3B via Ollama) | works end to end — see below |

Known warning: `StarletteDeprecationWarning` from FastAPI's TestClient about `httpx` (third-party, test-only).

## Backend tests (`backend/tests`)
All run against a real PostgreSQL + pgvector database (`medibot_test`, truncated between tests) with the
real embedding model; the LLM is replaced by a scripted `FakeLLM` through the provider hook (`set_llm_client`)
so generation paths are deterministic. Nothing patches the code under test.

| File | Covers |
|---|---|
| `test_safety.py` (50 cases incl. parametrised) | emergency phrasings (chest pain, stroke, breathing, anaphylaxis, blue lips, overdose…), self-harm, negation ("no chest pain"), informational questions ("how do I recognise a heart attack") not escalated, pregnancy and young-infant fever rules, greetings |
| `test_config_and_units.py` | production config accepts a strong config and rejects weak/leaked secrets, localhost CORS and local DB; LLM model required; password policy + hashing; JWT round-trip and tamper detection; text splitter bounds; upload text-extraction validation; LLM JSON parsing |
| `test_auth.py` | httpOnly cookie + `/me`, terms and password policy, duplicate email (case-insensitive), login success/failure + audit, login rate limit, unauthenticated rejection, CSRF header required for cookie writes, Bearer auth, change password revokes other sessions, logout/logout-all, profile update, account deletion removes data |
| `test_chat.py` | grounded generation with validated citations (invalid `[n]` removed), no citations when nothing relevant, follow-ups use conversation history, conversations don't share context, emergency short-circuit (LLM not called), smalltalk, LLM failure → extractive with notice, no-LLM mode reported honestly, LLM risk/escalation flags used, safety risk floor overrides a low LLM risk, empty/oversized messages rejected, metadata persisted and returned in history, long conversation builds a summary and bounds context |
| `test_isolation_and_conversations.py` | user B cannot read/rename/delete/continue user A's conversation (404) and lists only their own; rename, search, delete; list ordered by recent activity |
| `test_escalations.py` | full lifecycle; consent required; one open request per conversation (409); "responded" requires a response; invalid transition rejected; internal notes hidden from the user; clinician/admin-only queue; cancel (and no double cancel); webhook notification status truthful |
| `test_retrieval.py` | a condition whose name contains another's ("Parsonage Turner syndrome" vs "Turner syndrome") gets only its own evidence; the shorter name still finds its own condition; a question naming both keeps both; unrelated questions get no evidence |
| `test_admin_and_health.py` | uploaded document becomes retrievable + audited; `.exe`, fake PDF and too-short text rejected; admin endpoints need admin; role change forces re-login; `/health`, `/ready`, `/status` and security headers |

Migration: a copy of the legacy v2.2 schema with data was stamped at `0001_baseline` and upgraded to
`0002`; users, conversations and messages were preserved and conversation delete then cascaded (verified
manually during development).

## Retrieval evaluation (`python -m app.scripts.eval_retrieval`)
Full index: 5,476 MedQuAD documents, 29,540 chunks. 20 in-scope questions (including lay phrasings such
as "I keep feeling thirsty and peeing a lot") and 8 out-of-scope questions.

* hit@5 (a source on the expected topic in the top 5): **20/20**
* best cosine similarity, in-scope: min 0.715, median 0.863
* best cosine similarity, out-of-scope: max 0.596, median 0.511
* Gate sweep: any value 0.60–0.70 kept 20/20 in-scope and rejected 8/8 out-of-scope. **0.66** was chosen
  (middle of the margin); strong keyword matches are allowed down to 0.61.
* Retrieval latency: 15–300 ms per query on the laptop.
* Overlapping condition names (12 questions such as "What is Parsonage-Turner syndrome?" next to
  "Turner syndrome", Wolff-Parkinson-White next to Parkinson's): first source on the named condition
  **12/12**, share of the top 5 on it **0.93**. Before the 2026-12-13 ranking fix: 10/12 and 0.83, and
  Parsonage-Turner got 1 matching source of 5 (four were Turner syndrome). The keyword search now ranks a
  chunk by how much of the question it covers, each word weighted by rarity, and when a document's title
  contains every rare word of the question, evidence lacking any of them is dropped (not when a rare word is
  used twice, e.g. "Is Parsonage-Turner syndrome related to Turner syndrome?", which keeps evidence for both). Cost on Neon, measured
  from India: about 450 ms instead of 380 ms for a short question, 730 ms instead of 400 ms for a long one.

Limitations: 28 questions is a small set chosen by the developer; it measures topical relevance of
retrieval, not answer correctness. Clinical validation of answers has not been done.

## Browser end-to-end (production build, `next start` + uvicorn, built-in browser)
| Step | Result |
|---|---|
| Landing page renders, links to register/privacy | ✔ |
| Register: short password rejected client-side; reserved `.test` email rejected by server with a readable message; valid registration with consent → redirected to chat | ✔ |
| Ask a question with the LLM unreachable → extractive answer with 3 NIH sources, "Quoted from knowledge base · AI unavailable" badge, links to original pages | ✔ |
| Emergency message ("crushing chest pain spreading to his left arm…") → red emergency banner with configured number, no LLM call | ✔ |
| Request clinician review: consent required; confirmation says "in the clinician review queue", no promise of a response time | ✔ |
| Clinician: queue shows request, detail shows shared snapshot, assign → in review, send response → responded, full timeline | ✔ |
| Admin: stats (5,476 docs / 29,540 chunks), upload TXT (indexed), `.exe` rejected, fake PDF rejected, request without CSRF header → 403, delete document, audit log shows events | ✔ |
| Patient 2 via API: other user's conversation/escalation → 404, clinician/admin endpoints → 403, chat into another user's conversation → 404 | ✔ |

Issues found and fixed during the walkthrough: `create_user` accepted emails the API would reject
(now validated the same way); header sign-out button lacked an accessible name; admin tab labels were
mis-capitalised; chat had no hint during slow (cold-start) responses.

## Docker
* `docker compose build`: backend image **750 MB** (python:3.12-slim, embedding model baked in, non-root) — the
  v2.2 image was 2.09 GB; frontend image 329 MB (Next standalone, non-root).
* `docker compose up` on a fresh volume: database healthy → backend ran both migrations → `/api/v1/ready`
  returned 200 about 6 s after start; frontend container served pages and proxied `/api/*` to the backend.
* Register + chat through the frontend container worked; the embedding model loaded from the image with
  network downloads disabled (`HF_HUB_OFFLINE=1`); with the LLM unreachable the reply said so explicitly.
* Memory after the embedding model loaded: backend 283 MiB, frontend 34 MiB, Postgres 42 MiB — the backend
  fits a 512 MB instance.
* Local quirk: Docker Desktop kept a stale reservation on host port 8000 after the dev server stopped, so the
  check used host ports 18000/13000 via an override file. This is a Docker Desktop issue, not a compose-file issue.

## LLM generation
Unit/integration tests use a scripted fake LLM injected through the provider interface. In addition, a real
model was run end to end: **Qwen 2.5 3B Instruct on Ollama (CPU only)** via the `openai_compatible` provider,
through the production frontend build. (No cloud provider key was available; Claude Code's own credentials
were deliberately not used for the app.)

| Question | Time | Result |
|---|---|---|
| What are the early symptoms of type 2 diabetes? | 42 s | generated, grounded, cites NIDDK source `[2]`; chip links to the source card |
| How is it usually treated? (follow-up) | 50 s | follow-up correctly rewritten to diabetes treatment; grounded + "parts are general information" notice |
| What's the capital of Australia? | 15 s | answered without sources; the model omitted the requested scope reminder → now added deterministically (notice "designed for health questions") |
| Mild headache since this morning, no other symptoms | 30 s | grounded in the knowledge-base article "Headache", low risk, advises seeing a clinician if it persists |

Times are for a 3B model on a laptop CPU; a hosted provider is typically a few seconds.

Bugs found by this run, now fixed:
1. **Self-hosted proxy timeout** — `next start` proxied `/api/*` with a ~30 s timeout, so slow answers became
   HTTP 500 ("socket hang up") although the backend finished. Set `experimental.proxyTimeout` to 120 s
   (Vercel's CDN limit is also 120 s).
2. **Unbounded turn time** — up to three LLM calls per turn, each 45 s and retried on timeout, could exceed
   any proxy limit. Now: timeouts are not retried; helper calls (follow-up rewrite, summary) get 15 s; the
   answer gets 60 s. New unit test covers retry vs. timeout behaviour.
3. **Wrongly signed out during server wake-up** — any `/auth/me` failure was treated as "signed out". Now
   only 401 is; other failures are retried for ~1 minute, then a "connection problem" screen with retry is
   shown. Verified by stopping the backend, reloading a conversation page and restarting the backend: the
   page waited and then returned to the same conversation. The login redirect also keeps the query string now.

## Final polish (after the walkthrough)
* Narrow screens: the header navigation scrolled sideways (cut off "Settings"). It is now a menu button below
  768 px; verified at 375×812.
* Clinician review screen now renders MediBot's replies as formatted text instead of raw Markdown.

## Live deployment checks (2026-12-12)
Deployed per DEPLOYMENT.md: Vercel (`medibot-v23.vercel.app`) → Render (`medibot-api-v23`, Singapore, free)
→ Neon (`medibot-v23`, Postgres 16.16, pgvector 0.8.7, Singapore). LLM: Groq.

| Check | Result |
|---|---|
| Migrations on Neon | `0002_v23_schema`, all 9 tables, HNSW + GIN indexes |
| Knowledge base copied (pg_dump → Neon, ~2.5 min) | 5,476 sources / 29,540 chunks / 29,540 tsvectors, 175 MB |
| Retrieval on Neon | asthma question → 3 "Asthma" chunks (best 0.894); bread-baking → nothing (0.585 < 0.66 gate) |
| Groq model choice | `qwen/qwen3.8-27b`: grounded answers in ~2 s, follow-ups rewritten correctly, no `<think>` output. `openai/gpt-oss-120b` rejected: its hidden reasoning used up the 80-token follow-up-rewrite budget ("treatment of") |
| Render `/api/v1/ready` | database ok, schema `0002_v23_schema`, 29,540 chunks |
| `/api/v1/status` through Vercel's `/api` proxy | AI on, provider "Qwen3 27B on Groq" |
| Vercel response headers | CSP, HSTS (2 years, preload), `X-Frame-Options: DENY` |
| Live chat: early symptoms of type 2 diabetes | grounded, 3 NIH sources, a few seconds |
| Live chat: "How is it treated?" (follow-up) | grounded in 2 NIH diabetes sources |
| Live chat: crushing chest pain to left arm | emergency banner with 112 / 911 and clinician-review button |
| Admin console (admin created with `create_user` against Neon) | 5,476 documents, 29,540 chunks; Users/Audit tabs load |

Fixed after launch: 3 CDC files in MedQuAD have an empty `<Focus>`, so they were titled by file number
("0000199", "0000423", "0000424") and their template questions came out as "What is ?". The importer now uses
curated topics for those files (and a question-based fallback for any other), fills the topic into template
questions and collapses "??". The 3 documents were re-ingested locally and on Neon with
`--only 0000199,0000423,0000424 --replace`: 0 numeric titles, totals unchanged (5,476 / 29,540); "What is
vancomycin-resistant enterococci?" now retrieves "Vancomycin-resistant Enterococci (VRE)" (0.87). 3 new tests.

Also fixed after launch: 639 stored headings ended in "??" (as written in the cancer.gov source data, e.g.
"Who is at risk for Anal Cancer??"), which showed in quoted answers. Collapsed to a single "?" with one SQL
update, locally and on Neon: 0 remaining; full-text vectors recomputed automatically (29,540 / 29,540).
Stored embeddings were not recomputed (one extra "?" in the embedded heading has no practical effect);
"Who is at risk for anal cancer?" still retrieves the "Anal Cancer" document on Neon (0.876).

Dead source links (2026-12-13): MedQuAD's 2017 links were checked one by one with
`python -m app.scripts.fix_source_links check` (5,476 links, 15 min). 71 still work; 2,148 had moved to a new
NIH/CDC address (mostly ghr.nlm.nih.gov and nlm.nih.gov/medlineplus → medlineplus.gov) and now point there;
3,257 are gone (all 2,684 GARD rare-disease pages, NINDS, NIDDK, NIHSeniorHealth, some cancer.gov and CDC
pages) and now open a MedlinePlus search for the document's title. CDC blocks scripts with 403, so its 59
links were re-checked in a browser: 6 corrected by hand (5 still work, whipworm moved). Applied locally and on
Neon: 5,405 updated, a second run changes nothing, 0 old GARD links left. Source links in answers now say
"Search MedlinePlus for this topic" when they lead to a search. 5 new tests. Answers already saved in past
conversations keep the old links.

## Not tested / out of scope
* Load and soak testing; multi-instance rate limiting.
* Real escalation webhook delivery to Slack/Teams (logic tested with no webhook configured).
* Screen-reader testing with NVDA/VoiceOver (semantic HTML, labels, focus-visible and dialog focus handled; not audited with assistive tech).
* Clinical accuracy of generated answers.
