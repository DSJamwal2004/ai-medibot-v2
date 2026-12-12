# Risk Register

Likelihood/Impact: L / M / H. "Mitigation" lists what is implemented in code; "Residual" is what remains for the operator.

| ID | Risk | Area | L | I | Mitigation | Residual / owner action |
|---|---|---|---|---|---|---|
| R1 | Leaked JWT secret (committed in git history, pushed to GitHub) used to forge sessions | Security | H | H | Secret rotated locally; `.env.example` now has no secret; app refuses weak/default secrets outside `local` | **Never reuse the old key.** Generate a new `SECRET_KEY` per environment. Consider rewriting git history if the repo is public. |
| R2 | Chatbot gives unsafe or wrong medical guidance (hallucination) | Clinical safety | M | H | Grounded prompting with numbered sources, citation validation, abstention when retrieval is weak, "general information" labelling, safety system prompt, no diagnosis/prescribing | Not clinically validated. Must not be marketed as a medical device. Human review of escalations. |
| R3 | Emergency missed by the deterministic screen | Clinical safety | M | H | Regex engine with variants, negation handling, tests; LLM also returns a risk level, highest of the two wins; emergency banner always shows emergency numbers | Keyword screens cannot catch every phrasing. Emergency numbers are configurable per region (`EMERGENCY_NUMBER`). |
| R4 | Health data sent to third-party LLM provider | Privacy | H (when LLM enabled) | H | Provider disclosure in UI and privacy notice; no data sent when provider=`none`; minimal context (current conversation only); no logging of message content | Operator must choose a provider with an acceptable DPA / no-training terms and confirm data residency. Free tiers may have weaker terms — verify before use with real users. |
| R5 | Regulatory non-compliance (GDPR special-category data, India DPDP 2023, HIPAA if US covered entity, medical-device rules) | Legal | M | H | Consent at registration, account + data deletion, data minimisation, audit trail, access control | **No compliance is claimed.** Jurisdiction-specific legal review required before real patient use. |
| R6 | Cross-user data access | Security | L | H | Every query scoped by `user_id`; ownership checks in services; integration tests for isolation; clinician access limited to escalated conversations | Keep tests in CI. |
| R7 | Brute-force / abuse / LLM cost exhaustion | Security/cost | M | M | Per-IP and per-user rate limits on auth and chat; message length cap; LLM max tokens | Limiter is in-process: with >1 instance use a shared store (Redis) or edge limits. |
| R8 | Free-tier cold starts & limits (Render sleep ~1 min wake, Neon scale-to-zero, LLM free-tier rate limits) | Availability | H | M | Health checks, frontend "waking server" state, retries, honest errors | Use paid tiers for real users. |
| R9 | Knowledge base out of date (MedQuAD collected 2017–2019) | Content | H | M | Sources show origin and URL; answers tell users to confirm with professionals | Periodic refresh from current authoritative sources. |
| R10 | Malicious document upload | Security | L | M | Admin-only, size cap, extension + magic-byte check, text extraction only, no file kept, no execution | — |
| R11 | Escalation implies a doctor will respond when nobody is on call | Clinical/ops | M | H | Status wording is truthful; "notified" only on confirmed webhook delivery; SLA disclaimer | Operator must staff the clinician queue before enabling for real users. |
| R12 | Prompt injection via user input or documents | Security | M | M | System prompt states sources are data; citations validated; model has no tools/actions | Residual risk inherent to LLMs. |
| R13 | Database loss | Ops | L | H | Managed Postgres with PITR (Neon); `pg_dump` backup/restore documented | Test restore periodically. |
| R14 | Dependency vulnerabilities | Security | M | M | Next 16, pinned deps, `npm audit` / `pip-audit` in CI | Keep Dependabot or periodic updates. |
