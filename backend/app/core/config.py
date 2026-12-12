"""Application settings, loaded from environment variables (and `.env` in local dev).

Startup validation refuses insecure configuration outside the `local` environment.
"""
from __future__ import annotations

import json
from functools import lru_cache
from typing import Annotated, Literal, Optional

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

_WEAK_SECRETS = {
    "",
    "change-me",
    "change-me-in-production-use-random-32-byte-string",
}
# SHA-256 of the key that was committed to the repository in .env.example (commit 1361500).
# Only the hash is kept here so the leaked value is refused without being repeated in source.
_LEAKED_SECRET_SHA256 = {"83963373b6715160f264267bc2fe3e3f8ce3fd3955ce9f16eb97282905136987"}


def _is_weak_secret(value: str) -> bool:
    import hashlib

    return (
        value in _WEAK_SECRETS
        or len(value) < 32
        or hashlib.sha256(value.encode()).hexdigest() in _LEAKED_SECRET_SHA256
    )


class Settings(BaseSettings):
    # ../.env lets `uvicorn` run from backend/ with the repository-level .env; a backend/.env overrides it.
    model_config = SettingsConfigDict(env_file=("../.env", ".env"), env_file_encoding="utf-8", extra="ignore")

    # ── App ──────────────────────────────────────────────────────────────────
    PROJECT_NAME: str = "AI MediBot"
    VERSION: str = "2.3.0"
    API_V1_STR: str = "/api/v1"
    ENVIRONMENT: Literal["local", "test", "staging", "production"] = "local"
    LOG_LEVEL: str = "INFO"
    # Comma-separated or JSON list. Only needed when the browser calls the API directly
    # (the default frontend proxies /api through its own origin, so CORS is not used).
    CORS_ORIGINS: Annotated[list[str], NoDecode] = Field(default_factory=lambda: ["http://localhost:3000"])
    EMERGENCY_NUMBER: str = "112 / 911"
    TRUST_PROXY_HEADERS: bool = False  # set true behind Render/Vercel proxies to read X-Forwarded-For

    # ── Security ─────────────────────────────────────────────────────────────
    SECRET_KEY: str = ""
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 8
    COOKIE_NAME: str = "medibot_session"
    COOKIE_SECURE: Optional[bool] = None  # defaults to True outside local/test
    COOKIE_DOMAIN: Optional[str] = None
    RATE_LIMIT_ENABLED: bool = True

    # ── Database ─────────────────────────────────────────────────────────────
    DATABASE_URL: str = "postgresql+psycopg://medibot:medibot@localhost:5432/medibot"
    DB_POOL_SIZE: int = 5
    DB_MAX_OVERFLOW: int = 5
    AUTO_MIGRATE: bool = True

    # ── LLM ──────────────────────────────────────────────────────────────────
    LLM_PROVIDER: Literal["none", "openai_compatible", "anthropic"] = "none"
    LLM_MODEL: str = ""
    LLM_API_KEY: Optional[str] = None
    LLM_BASE_URL: Optional[str] = None  # e.g. https://api.groq.com/openai/v1 or http://localhost:11434/v1
    LLM_TEMPERATURE: float = 0.2
    LLM_MAX_TOKENS: int = 900
    # Per-turn budget: helper calls (follow-up rewrite, summary) + answer must stay under ~110 s,
    # the proxy limit in front of the API (Vercel CDN and the Next.js rewrite proxy both use 120 s).
    LLM_TIMEOUT_SECONDS: float = 60.0
    LLM_HELPER_TIMEOUT_SECONDS: float = 15.0
    LLM_PROVIDER_LABEL: Optional[str] = None  # display name shown to users, e.g. "Groq (Llama 3.3 70B)"

    # ── RAG ──────────────────────────────────────────────────────────────────
    EMBEDDING_MODEL: str = "BAAI/bge-small-en-v1.5"
    EMBEDDING_DIM: int = 384
    EMBEDDING_CACHE_DIR: Optional[str] = None
    RAG_TOP_K: int = 5
    RAG_CANDIDATES: int = 30
    # Minimum cosine similarity for a chunk to count as evidence. Tuned on the evaluation set (see TEST_REPORT.md).
    RAG_MIN_SIMILARITY: float = 0.66
    MAX_UPLOAD_MB: int = 10

    # ── Conversation memory ──────────────────────────────────────────────────
    HISTORY_MAX_MESSAGES: int = 10
    HISTORY_MAX_CHARS: int = 6000
    MAX_MESSAGE_CHARS: int = 4000

    # ── Escalation ───────────────────────────────────────────────────────────
    ESCALATION_WEBHOOK_URL: Optional[str] = None
    PUBLIC_APP_URL: Optional[str] = None  # frontend URL, used in notification links

    # ── Bootstrap admin (optional, created on startup if both set and user absent) ──
    BOOTSTRAP_ADMIN_EMAIL: Optional[str] = None
    BOOTSTRAP_ADMIN_PASSWORD: Optional[str] = None

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def _parse_origins(cls, v):
        if isinstance(v, str):
            v = v.strip()
            if v.startswith("["):
                return json.loads(v)
            return [o.strip() for o in v.split(",") if o.strip()]
        return v

    @field_validator("DATABASE_URL")
    @classmethod
    def _normalise_db_url(cls, v: str) -> str:
        # Managed providers hand out postgres:// or postgresql:// URLs; we use the psycopg 3 driver.
        for prefix in ("postgres://", "postgresql://"):
            if v.startswith(prefix):
                return "postgresql+psycopg://" + v[len(prefix):]
        return v

    @model_validator(mode="after")
    def _validate_security(self):
        if self.ENVIRONMENT in ("staging", "production"):
            if _is_weak_secret(self.SECRET_KEY):
                raise ValueError(
                    "SECRET_KEY is missing, too short or a known/leaked value. "
                    "Generate one with: python -c \"import secrets; print(secrets.token_hex(32))\""
                )
            if any("localhost" in o or o == "*" for o in self.CORS_ORIGINS):
                raise ValueError("CORS_ORIGINS must not contain localhost or '*' in staging/production")
            if "localhost" in self.DATABASE_URL or "medibot:medibot@" in self.DATABASE_URL:
                raise ValueError("DATABASE_URL points at a local/development database")
        elif not self.SECRET_KEY:
            # local/test convenience: an ephemeral key (sessions do not survive restarts)
            import secrets

            object.__setattr__(self, "SECRET_KEY", secrets.token_hex(32))
        if self.LLM_PROVIDER != "none" and not self.LLM_MODEL:
            raise ValueError("LLM_MODEL must be set when LLM_PROVIDER is not 'none'")
        if self.LLM_PROVIDER == "openai_compatible" and not self.LLM_BASE_URL:
            object.__setattr__(self, "LLM_BASE_URL", "https://api.openai.com/v1")
        return self

    @property
    def cookie_secure(self) -> bool:
        if self.COOKIE_SECURE is not None:
            return self.COOKIE_SECURE
        return self.ENVIRONMENT not in ("local", "test")

    @property
    def is_production(self) -> bool:
        return self.ENVIRONMENT in ("staging", "production")

    @property
    def llm_label(self) -> str:
        if self.LLM_PROVIDER == "none":
            return "none"
        return self.LLM_PROVIDER_LABEL or self.LLM_MODEL


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
